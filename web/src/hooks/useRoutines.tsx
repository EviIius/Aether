import { useEffect, useMemo, useRef } from "react";
import { useQuery, useQueryClient, type Query } from "@tanstack/react-query";
import { BellRing } from "lucide-react";
import { useNavigate } from "react-router";
import { toast } from "sonner";
import { api, type Chat } from "@/lib/api";
import { routinesByChat, type Routine } from "@/lib/routines";
import { isWatch } from "@/lib/watches";
import { openSchedule } from "@/stores/scheduling";
import { RoutineChip } from "@/components/chat/RoutineChip";
import { useTaskActions } from "./useTasks";

/** How often the list is asked for: soon again while something is under way. */
export const pace = (query: Query<Routine[]>) =>
  query.state.data?.some(
    (task) => task.last_status === "running" || task.watch?.looking,
  )
    ? 3000
    : 60_000;

/** Change a scheduled task, in the sheet for its kind. */
export function editTask(routine: Routine) {
  openSchedule(
    routine.kind === "brief"
      ? { kind: "brief" }
      : isWatch(routine)
        ? { kind: "watch", routine }
        : { kind: "task", routine },
  );
}

/** Scheduled tasks for the app shell: which chats have one, the chip in their header, and
 * noticing when one runs. */
export function useRoutines(
  defaultPrompt: (chat: Chat) => string,
  /** The address of the page that's open. */
  here: string,
) {
  const query = useQueryClient();
  const navigate = useNavigate();
  const actions = useTaskActions();
  const routines = useQuery({
    queryKey: ["routines"],
    queryFn: () => api<Routine[]>("/routines"),
    // While the app is on screen, notice a scheduled run within a minute and show it
    // streaming in its thread. Paused while the app is in the background.
    refetchInterval: pace,
  });
  const place = useRef(here);
  place.current = here;
  // A watch has something to tell while you're elsewhere in the app: said there too. What it
  // told before the app was opened waits on Home.
  const told = useRef<Set<string> | null>(null);
  useEffect(() => {
    if (!routines.data) return;
    const known = told.current;
    const alerts = routines.data.filter(isWatch).flatMap((task) => {
      const { alert, title } = task.watch;
      return alert ? [{ ...alert, title, chat: task.chat_id }] : [];
    });
    told.current = new Set([
      ...(known ?? []),
      ...alerts.map((alert) => alert.message_id),
    ]);
    if (!known) return;
    for (const { head, title, chat, message_id: message } of alerts)
      if (!known.has(message) && !["/", `/c/${chat}`].includes(place.current))
        toast(head, {
          id: `watch-${chat}`,
          description: title,
          icon: <BellRing aria-hidden className="size-4 text-brand" />,
          duration: 12_000,
          action: {
            label: "Open",
            onClick: () => void navigate(`/c/${chat}#m-${message}`),
          },
        });
  }, [routines.data, navigate]);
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
        if (routine.kind === "watch")
          void query.invalidateQueries({ queryKey: ["inbox"] });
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
    watching: routines.data?.filter(isWatch).map((r) => r.chat_id) ?? [],
    /** Try again: a watch's look that failed isn't written again, it looks. */
    look: (chatId: string) => {
      const routine = byChat.get(chatId);
      if (routine) void actions.look(routine);
    },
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
          onRunNow={() =>
            void (isWatch(routine)
              ? actions.look(routine)
              : actions.runNow(routine))
          }
          onToggle={() => void actions.toggle(routine)}
          onEdit={() => editTask(routine)}
          onRemove={() => void actions.remove(routine)}
        />
      ) : null;
    },
  };
}
