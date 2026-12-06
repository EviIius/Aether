import { useQuery } from "@tanstack/react-query";
import { Brain, CalendarClock } from "lucide-react";
import { Link } from "react-router";
import { api, type MemoryItem } from "@/lib/api";
import type { Routine } from "@/lib/routines";

const DAY = 24 * 60 * 60 * 1000;
const STATUS: Record<string, string> = {
  running: "Running since",
  skipped: "Skipped",
  error: "Didn't finish",
  stopped: "Stopped",
};

/** What changed while you were away: routines that ran in the last day and memory
 * suggestions waiting for a Save. Nothing to show, nothing drawn. */
export function HomeFeed({
  onSettings,
  now = Date.now(),
  preview,
}: {
  onSettings: (pane: string) => void;
  now?: number;
  preview?: { routines: Routine[]; memory: MemoryItem[] };
}) {
  const routines = useQuery({
    queryKey: ["routines"],
    queryFn: () => api<Routine[]>("/routines"),
    enabled: !preview,
  });
  const memory = useQuery({
    queryKey: ["memory"],
    queryFn: () => api<MemoryItem[]>("/memory"),
    enabled: !preview,
  });
  const ran = (preview?.routines ?? routines.data ?? [])
    .filter(
      (r) => r.last_run_at && now - new Date(r.last_run_at).getTime() < DAY,
    )
    .sort((a, b) => (b.last_run_at ?? "").localeCompare(a.last_run_at ?? ""))
    .slice(0, 3);
  const waiting = (preview?.memory ?? memory.data ?? []).filter(
    (m) => m.status === "pending",
  ).length;
  if (!ran.length && !waiting) return null;
  return (
    <section
      data-slot="home-feed"
      aria-label="Since you were last here"
      className="mx-auto mt-6 w-full max-w-[var(--thread-w)]"
    >
      <h2
        data-slot="history-group"
        className="mb-2 px-1 text-[11px] uppercase tracking-wide text-fg-3"
      >
        Since you were last here
      </h2>
      <ul className="space-y-1.5">
        {ran.map((routine) => (
          <li key={routine.id}>
            <Link
              to={"/c/" + routine.chat_id}
              className="flex min-h-11 items-center gap-3 rounded-lg border border-line bg-surface px-3 py-2 text-sm hover:bg-surface-2"
            >
              <CalendarClock
                className="size-4 shrink-0 text-fg-2"
                aria-hidden
              />
              <span className="min-w-0 flex-1 truncate">
                {routine.chat_title}
              </span>
              <span className="meta shrink-0">
                {STATUS[routine.last_status ?? ""] ?? "Ran"}{" "}
                {new Date(routine.last_run_at!).toLocaleTimeString(undefined, {
                  hour: "numeric",
                  minute: "2-digit",
                })}
              </span>
            </Link>
          </li>
        ))}
        {waiting > 0 && (
          <li>
            <button
              type="button"
              onClick={() => onSettings("Memory")}
              className="flex min-h-11 w-full items-center gap-3 rounded-lg border border-line bg-surface px-3 py-2 text-left text-sm hover:bg-surface-2"
            >
              <Brain className="size-4 shrink-0 text-fg-2" aria-hidden />
              <span className="min-w-0 flex-1">
                {waiting === 1
                  ? "1 memory suggestion is waiting for your Save"
                  : `${waiting} memory suggestions are waiting for your Save`}
              </span>
              <span className="meta shrink-0">Review</span>
            </button>
          </li>
        )}
      </ul>
    </section>
  );
}
