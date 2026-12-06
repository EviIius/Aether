import { useEffect, useMemo, useRef, useState } from "react";
import { useQuery, type QueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { api, type Chat } from "@/lib/api";
import type { components } from "@/lib/api-types";
import { attachRun } from "@/lib/sse";
import { routinesByChat, type Routine } from "@/lib/routines";
import { RoutineChip } from "@/components/chat/RoutineChip";
import {
  RoutineDialog,
  type RoutineDraft,
} from "@/components/chat/RoutineDialog";

type RunResponse = components["schemas"]["RunResponse"];

/** Routines for the app shell: which chats are routines, the header chip and the dialog. */
export function useRoutines(
  query: QueryClient,
  defaultPrompt: (chat: Chat) => string,
) {
  const routines = useQuery({
    queryKey: ["routines"],
    queryFn: () => api<Routine[]>("/routines"),
    // While the app is on screen, notice a scheduled run within a minute and show it
    // streaming in its thread. Paused while the app is in the background.
    refetchInterval: 60_000,
  });
  const lastRuns = useRef<Map<string, string | null> | null>(null);
  useEffect(() => {
    if (!routines.data) return;
    const previous = lastRuns.current;
    lastRuns.current = new Map(
      routines.data.map((r) => [r.id, r.last_run_at ?? null]),
    );
    for (const routine of routines.data)
      if (
        previous?.has(routine.id) &&
        previous.get(routine.id) !== (routine.last_run_at ?? null)
      ) {
        void query.invalidateQueries({ queryKey: ["active"] });
        void query.invalidateQueries({ queryKey: ["chat", routine.chat_id] });
        void query.invalidateQueries({ queryKey: ["chats"] });
      }
  }, [routines.data, query]);
  const byChat = useMemo(() => routinesByChat(routines.data), [routines.data]);
  const [editing, setEditing] = useState<{
    chat: Chat;
    prompt: string;
    schedule?: { days: number[]; time: string };
  } | null>(null);
  // A Library chat's routine starts with web search off: it's about your files.
  const refresh = () => query.invalidateQueries({ queryKey: ["routines"] });
  const guard = async (work: () => Promise<unknown>, done?: string) => {
    try {
      await work();
      if (done) toast(done);
      return true;
    } catch (error) {
      toast.error(
        error instanceof Error && error.message
          ? error.message
          : "Something went wrong. Try again.",
      );
      return false;
    } finally {
      void refresh();
    }
  };
  const runNow = (routine: Routine) =>
    guard(async () => {
      const response = await api<RunResponse>(
        `/routines/${routine.id}/run`,
        {},
      );
      await query.invalidateQueries({ queryKey: ["chat", routine.chat_id] });
      attachRun(
        response.run_id,
        routine.chat_id,
        response.assistant_message,
        query,
      );
    });
  const remove = (routine: Routine) =>
    guard(
      () => api(`/routines/${routine.id}`, undefined, "DELETE"),
      "Routine removed. The chat stays.",
    );
  const edit = (chat: Chat) =>
    setEditing({ chat, prompt: defaultPrompt(chat) });
  /** Open the dialog from a typed schedule ("every weekday at 7, brief me…"). */
  const offer = (
    chat: Chat,
    prompt: string,
    schedule: { days: number[]; time: string },
  ) => setEditing({ chat, prompt, schedule });
  const chip = (chatId: string | undefined) => {
    const routine = chatId ? byChat.get(chatId) : undefined;
    if (!routine) return null;
    return (
      <RoutineChip
        routine={routine}
        onRunNow={() => void runNow(routine)}
        onToggle={() =>
          void guard(
            () =>
              api(
                `/routines/${routine.id}`,
                { enabled: !routine.enabled },
                "PATCH",
              ),
            routine.enabled ? "Routine paused" : "Routine resumed",
          )
        }
        onEdit={() =>
          setEditing({ chat: { id: routine.chat_id } as Chat, prompt: "" })
        }
        onRemove={() => void remove(routine)}
      />
    );
  };
  const current = editing ? byChat.get(editing.chat.id) : undefined;
  const dialog = editing && (
    <RoutineDialog
      key={editing.chat.id + (current?.id ?? "")}
      open
      routine={current}
      defaultPrompt={editing.prompt}
      defaultSchedule={editing.schedule}
      defaultWeb={!editing.chat.library_enabled}
      onClose={() => setEditing(null)}
      onSave={(draft: RoutineDraft) =>
        guard(
          () =>
            current
              ? api(`/routines/${current.id}`, draft, "PATCH")
              : api(`/chats/${editing.chat.id}/routine`, draft, "PUT"),
          current ? "Routine saved" : "This chat is now a routine",
        )
      }
      onRemove={
        current
          ? () => {
              setEditing(null);
              void remove(current);
            }
          : undefined
      }
    />
  );
  const runIds = useMemo(
    () =>
      new Set((routines.data ?? []).flatMap((r) => r.run_message_ids ?? [])),
    [routines.data],
  );
  return {
    byChat,
    runIds,
    chatIds: routines.data?.map((r) => r.chat_id) ?? [],
    edit,
    offer,
    chip,
    dialog,
  };
}
