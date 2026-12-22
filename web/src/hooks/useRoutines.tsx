import { useEffect, useMemo, useRef } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api, type Chat } from "@/lib/api";
import { routinesByChat, type Routine } from "@/lib/routines";
import { openSchedule } from "@/stores/scheduling";
import { RoutineChip } from "@/components/chat/RoutineChip";
import { useTaskActions } from "./useTasks";

/** Change a scheduled task, in the sheet for its kind. */
export function editTask(routine: Routine) {
  openSchedule(
    routine.kind === "brief" ? { kind: "brief" } : { kind: "task", routine },
  );
}

/** Scheduled tasks for the app shell: which chats have one, the chip in their header, and
 * noticing when one runs. */
export function useRoutines(defaultPrompt: (chat: Chat) => string) {
  const query = useQueryClient();
  const actions = useTaskActions();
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
        if (routine.kind === "brief")
          void query.invalidateQueries({ queryKey: ["brief"] });
      }
  }, [routines.data, query]);
  const byChat = useMemo(() => routinesByChat(routines.data), [routines.data]);
  const runIds = useMemo(
    () =>
      new Set((routines.data ?? []).flatMap((r) => r.run_message_ids ?? [])),
    [routines.data],
  );
  return {
    byChat,
    runIds,
    chatIds: routines.data?.map((r) => r.chat_id) ?? [],
    /** Put a chat on a schedule, or change the one it has. */
    edit: (chat: Chat) => {
      const routine = byChat.get(chat.id);
      if (routine) editTask(routine);
      else
        openSchedule({
          kind: "task",
          chatId: chat.id,
          prompt: defaultPrompt(chat),
          // A Library chat starts with web search off: it's about your files.
          web: !chat.library_enabled,
        });
    },
    chip: (chatId: string | undefined) => {
      const routine = chatId ? byChat.get(chatId) : undefined;
      return routine ? (
        <RoutineChip
          routine={routine}
          onRunNow={() => void actions.runNow(routine)}
          onToggle={() => void actions.toggle(routine)}
          onEdit={() => editTask(routine)}
          onRemove={() => void actions.remove(routine)}
        />
      ) : null;
    },
  };
}
