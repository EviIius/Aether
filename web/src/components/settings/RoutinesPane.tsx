import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { api } from "@/lib/api";
import { describeSchedule, nextRunLabel, type Routine } from "@/lib/routines";

/** Settings › Routines: every scheduled chat in one list. */
export function RoutinesPane({
  onOpen,
  preview,
}: {
  onOpen?: () => void;
  preview?: Routine[];
}) {
  const query = useQueryClient();
  const state = useQuery({
    queryKey: ["routines"],
    queryFn: () => api<Routine[]>("/routines"),
    enabled: !preview,
  });
  const routines = preview ?? state.data;
  const [busy, setBusy] = useState(false);
  const act = async (work: () => Promise<unknown>, done: string) => {
    setBusy(true);
    try {
      await work();
      toast(done);
    } catch (error) {
      toast.error(
        error instanceof Error && error.message
          ? error.message
          : "Something went wrong. Try again.",
      );
    } finally {
      setBusy(false);
      void query.invalidateQueries({ queryKey: ["routines"] });
    }
  };
  return (
    <div className="space-y-5">
      <p className="text-sm text-fg-2">
        A routine is a chat that asks the same thing on a schedule and sends the
        start of each answer to your phone. Make one from a chat's menu › Repeat
        on a schedule…, or type “every weekday at 7, brief me on…” in a chat.
      </p>
      {routines?.length ? (
        <ul className="space-y-2" aria-label="Routines">
          {routines.map((routine) => (
            <li
              key={routine.id}
              className="flex flex-wrap items-center gap-2 rounded-lg border border-line p-3"
            >
              <div className="min-w-0 flex-1 basis-60">
                <Link
                  to={"/c/" + routine.chat_id}
                  onClick={onOpen}
                  className="block truncate font-medium hover:underline"
                >
                  {routine.chat_title}
                </Link>
                <p className="text-xs text-fg-2">
                  {describeSchedule(routine.schedule)} ·{" "}
                  {routine.enabled
                    ? nextRunLabel(routine.next_run_at)
                    : "Paused"}
                  {routine.web ? " · searches the web" : ""}
                </p>
                <p className="truncate text-xs text-fg-3">“{routine.prompt}”</p>
              </div>
              <div className="ml-auto flex shrink-0 flex-wrap gap-1">
                <Button
                  variant="outline"
                  disabled={busy}
                  aria-label={`Run “${routine.chat_title}” now`}
                  onClick={() =>
                    void act(
                      () => api(`/routines/${routine.id}/run`, {}),
                      "Running now. The answer goes to its chat.",
                    )
                  }
                >
                  Run now
                </Button>
                <Button
                  variant="outline"
                  disabled={busy}
                  aria-label={`${routine.enabled ? "Pause" : "Resume"} “${routine.chat_title}”`}
                  onClick={() =>
                    void act(
                      () =>
                        api(
                          `/routines/${routine.id}`,
                          { enabled: !routine.enabled },
                          "PATCH",
                        ),
                      routine.enabled ? "Routine paused" : "Routine resumed",
                    )
                  }
                >
                  {routine.enabled ? "Pause" : "Resume"}
                </Button>
                <Button
                  variant="ghost"
                  disabled={busy}
                  className="text-danger"
                  aria-label={`Stop repeating “${routine.chat_title}”`}
                  onClick={() =>
                    void act(
                      () => api(`/routines/${routine.id}`, undefined, "DELETE"),
                      "Routine removed. The chat stays.",
                    )
                  }
                >
                  Remove
                </Button>
              </div>
            </li>
          ))}
        </ul>
      ) : (
        <p className="text-sm text-fg-3">
          {state.isLoading && !preview ? "Loading…" : "No routines yet."}
        </p>
      )}
    </div>
  );
}
