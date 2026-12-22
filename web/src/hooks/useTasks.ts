import { useMemo } from "react";
import { useQueryClient, type QueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { api, type RunResponse } from "@/lib/api";
import { ask } from "@/lib/ask";
import type { Routine } from "@/lib/routines";
import { attachRun } from "@/lib/sse";

export const refreshTasks = (query: QueryClient) =>
  Promise.all([
    query.invalidateQueries({ queryKey: ["routines"] }),
    query.invalidateQueries({ queryKey: ["brief"] }),
  ]);

export function whatWentWrong(error: unknown) {
  return error instanceof Error && error.message
    ? error.message
    : "Something went wrong. Try again.";
}

/** What can be done with a scheduled task, wherever it's shown: its chat's header, the
 * Scheduled page, Home. Each says what went wrong and returns whether it worked. */
export function useTaskActions() {
  const query = useQueryClient();
  return useMemo(() => {
    const guard = async (work: () => Promise<unknown>, done?: string) => {
      try {
        await work();
        if (done) toast(done);
        return true;
      } catch (error) {
        toast.error(whatWentWrong(error));
        return false;
      } finally {
        void refreshTasks(query);
      }
    };
    return {
      guard,
      /** Run it this minute; its chat, Home and the page follow the run live. */
      runNow: (routine: Pick<Routine, "id" | "chat_id">) =>
        guard(async () => {
          const response = await api<RunResponse>(
            `/routines/${routine.id}/run`,
            {},
          );
          await query.invalidateQueries({
            queryKey: ["chat", routine.chat_id],
          });
          attachRun(
            response.run_id,
            routine.chat_id,
            response.assistant_message,
            query,
          );
        }),
      toggle: (routine: Routine) =>
        guard(() =>
          api(
            `/routines/${routine.id}`,
            { enabled: !routine.enabled },
            "PATCH",
          ),
        ),
      remove: async (routine: Routine) => {
        const brief = routine.kind === "brief";
        if (
          !(await ask({
            title: brief
              ? "Stop the daily brief?"
              : `Remove “${routine.chat_title}”?`,
            text: brief
              ? "The briefs you have stay in their chat."
              : "It won't run again. The chat with its answers stays.",
            confirm: brief ? "Stop it" : "Remove",
            danger: true,
          }))
        )
          return false;
        return guard(
          () => api(`/routines/${routine.id}`, undefined, "DELETE"),
          brief ? "No more daily briefs" : "Removed. The chat stays.",
        );
      },
    };
  }, [query]);
}
