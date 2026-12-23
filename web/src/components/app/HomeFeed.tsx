import { useEffect, useRef, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  BellRing,
  Brain,
  CalendarClock,
  Check,
  ChevronRight,
  CircleAlert,
  ClipboardPen,
  FilePen,
  NotebookText,
} from "lucide-react";
import { Link } from "react-router";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { api, ApiError, type Inbox, type InboxItem } from "@/lib/api";
import { fileDrafts } from "@/lib/file-drafts";
import { DONE, itemCopy, itemKey, itemPath, waitingLabel } from "@/lib/inbox";
import { runCopy, timeOf, type Routine } from "@/lib/routines";
import { BriefCard } from "@/components/brief/BriefCard";

const DAY = 24 * 60 * 60 * 1000;
/** Rows shown before "Show all". */
const FIRST = 5;
/** How long a finished row says what happened before it leaves. */
const LINGER = 1400;

/** Home: today's brief, what's waiting for you (what a watch told, memory suggestions, form
 * values and changes to files to review, meeting notes), then scheduled tasks that ran in the
 * last day. Nothing to show, nothing drawn. */
export function HomeFeed({
  now = Date.now(),
  preview,
}: {
  now?: number;
  preview?: {
    routines: Routine[];
    inbox: InboxItem[];
    done?: Record<string, string>;
    brief?: React.ComponentProps<typeof BriefCard>["preview"];
    /** /design shows several lists; each region needs its own name. */
    label?: string;
  };
}) {
  const routines = useQuery({
    queryKey: ["routines"],
    queryFn: () => api<Routine[]>("/routines"),
    enabled: !preview,
  });
  const inbox = useQuery({
    queryKey: ["inbox"],
    queryFn: () => api<Inbox>("/inbox"),
    enabled: !preview,
  });
  const ran = (preview?.routines ?? routines.data ?? [])
    .filter(
      (r) =>
        // The brief has its own card, and what a watch told waits above.
        r.kind !== "brief" &&
        r.kind !== "watch" &&
        r.last_run_at &&
        now - new Date(r.last_run_at).getTime() < DAY,
    )
    .sort((a, b) => (b.last_run_at ?? "").localeCompare(a.last_run_at ?? ""))
    .slice(0, 3);
  const items = preview?.inbox ?? inbox.data?.items ?? [];
  const count = preview ? items.length : (inbox.data?.count ?? 0);
  // What a watch told is seldom and can't wait: it stands above the brief.
  const first = items.some((item) => item.kind === "watch");
  const waiting = items.length > 0 && (
    <Waiting
      items={items}
      count={count}
      done={preview?.done}
      label={preview?.label}
      now={now}
    />
  );
  return (
    <div
      data-slot="home-feed"
      className="home-feed mx-auto mt-6 w-full max-w-[var(--thread-w)] space-y-6"
    >
      {first && waiting}
      {(!preview || preview.brief) && <BriefCard preview={preview?.brief} />}
      {!first && waiting}
      {ran.length > 0 && (
        <section aria-label="Since you were last here">
          <h2 data-slot="history-group" className="waiting-heading">
            Since you were last here
          </h2>
          <ul className="task-list">
            {ran.map((routine) => {
              const run = routine.runs?.[0];
              return (
                <li key={routine.id}>
                  <Link
                    to={
                      `/c/${routine.chat_id}` +
                      (run?.message_id ? `#m-${run.message_id}` : "")
                    }
                    className="other"
                  >
                    <CalendarClock aria-hidden />
                    <span className="task-text">
                      <span className="task-title">{routine.chat_title}</span>
                      <span className="task-meta">
                        {[timeOf(routine.last_run_at!), run && runCopy(run)]
                          .filter(Boolean)
                          .join(" · ")}
                      </span>
                    </span>
                    <ChevronRight aria-hidden />
                  </Link>
                </li>
              );
            })}
          </ul>
        </section>
      )}
    </div>
  );
}

/** Everything that needs you, in one list. Each row is handled right here, or opens the
 * chat it came from; handled anywhere else, it leaves this list too. */
function Waiting({
  items,
  count,
  done: previewDone,
  label,
  now,
}: {
  items: InboxItem[];
  count: number;
  done?: Record<string, string>;
  label?: string;
  now: number;
}) {
  const query = useQueryClient();
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState<string | null>(null);
  const [done, setDone] = useState<Record<string, string>>(previewDone ?? {});
  const timers = useRef<number[]>([]);
  useEffect(
    () => () => {
      for (const timer of timers.current) window.clearTimeout(timer);
    },
    [],
  );
  const act = async (
    item: InboxItem,
    work: () => Promise<unknown>,
    after: string,
  ) => {
    const key = itemKey(item);
    setBusy(key);
    try {
      await work();
      setDone((current) => ({ ...current, [key]: after }));
      // Say what happened, then let the row go.
      timers.current.push(
        window.setTimeout(() => {
          void query.invalidateQueries({ queryKey: ["inbox"] });
          if (item.kind === "memory")
            void query.invalidateQueries({ queryKey: ["memory"] });
          if (["form", "edit"].includes(item.kind) && item.message_id)
            void query.invalidateQueries({
              queryKey: [
                item.kind === "form" ? "form-drafts" : "file-drafts",
                item.message_id,
              ],
            });
        }, LINGER),
      );
    } catch (error) {
      toast.error(
        error instanceof Error && error.message
          ? error.message
          : "Something went wrong. Try again.",
      );
    } finally {
      setBusy(null);
    }
  };
  const shown = open ? items : items.slice(0, FIRST);
  return (
    <section
      aria-label={label ? `Waiting for you · ${label}` : "Waiting for you"}
      data-slot="waiting"
    >
      <h2 data-slot="history-group" className="waiting-heading">
        Waiting for you
        <span className="waiting-count" aria-hidden>
          {count.toLocaleString()}
        </span>
        <span className="sr-only"> · {waitingLabel(count)}</span>
      </h2>
      <ul className="waiting-list">
        {shown.map((item) => {
          const key = itemKey(item);
          const copy = itemCopy(item, new Date(now));
          const path = itemPath(item);
          const note = done[key];
          const Icon =
            item.kind === "watch"
              ? BellRing
              : item.kind === "memory"
                ? Brain
                : item.kind === "form"
                  ? ClipboardPen
                  : item.kind === "edit"
                    ? FilePen
                    : item.failed
                      ? CircleAlert
                      : NotebookText;
          if (note)
            return (
              <li key={key} className="waiting-item" data-state="done">
                <span className="waiting-icon" aria-hidden>
                  <Check />
                </span>
                <p className="waiting-text" role="status">
                  <span className="waiting-title">{note}</span>
                  <span className="waiting-detail">{copy.title}</span>
                </p>
              </li>
            );
          const disabled = busy === key;
          return (
            <li
              key={key}
              className="waiting-item"
              data-kind={item.kind}
              data-state={item.failed ? "failed" : "waiting"}
            >
              <span className="waiting-icon" aria-hidden>
                <Icon />
              </span>
              <p className="waiting-text">
                <span className="waiting-kind">{copy.kind}</span>
                <span className="waiting-title">{copy.title}</span>
                <span className="waiting-detail">{copy.detail}</span>
              </p>
              <div className="waiting-actions">
                {item.kind === "watch" && (
                  <>
                    {path && (
                      <Button size="sm" asChild>
                        <Link
                          to={path}
                          aria-label={`Open what the watch for ${copy.kind} told you`}
                        >
                          Open
                        </Link>
                      </Button>
                    )}
                    <Button
                      size="sm"
                      variant="ghost"
                      disabled={disabled}
                      aria-label={`Dismiss “${item.text}”`}
                      onClick={() =>
                        void act(
                          item,
                          () => api(`/watches/${item.id}/seen`, {}),
                          DONE.dismiss,
                        )
                      }
                    >
                      Dismiss
                    </Button>
                  </>
                )}
                {item.kind === "memory" && (
                  <>
                    <Button
                      size="sm"
                      disabled={disabled}
                      aria-label={`Save “${item.text}” to your memory`}
                      onClick={() =>
                        void act(
                          item,
                          () => api(`/memory/${item.id}/save`, {}),
                          DONE.save,
                        )
                      }
                    >
                      Save
                    </Button>
                    <Button
                      size="sm"
                      variant="ghost"
                      disabled={disabled}
                      aria-label={`Don't save “${item.text}”`}
                      onClick={() =>
                        void act(
                          item,
                          () => api(`/memory/${item.id}`, undefined, "DELETE"),
                          DONE.forget,
                        )
                      }
                    >
                      Don't save
                    </Button>
                  </>
                )}
                {(item.kind === "form" || item.kind === "edit") && (
                  <>
                    {path && (
                      <Button size="sm" asChild>
                        <Link
                          to={path}
                          aria-label={`Review ${item.kind === "form" ? "values for" : "the changes to"} ${item.text}`}
                        >
                          Review
                        </Link>
                      </Button>
                    )}
                    <Button
                      size="sm"
                      variant="ghost"
                      disabled={disabled}
                      aria-label={`Discard ${item.kind === "form" ? "values for" : "the changes to"} ${item.text}`}
                      onClick={() =>
                        void act(
                          item,
                          () =>
                            item.kind === "form"
                              ? api(`/forms/drafts/${item.id}/dismiss`, {})
                              : fileDrafts.dismiss(item.id),
                          item.kind === "form" ? DONE.discard : DONE.drop,
                        )
                      }
                    >
                      Discard
                    </Button>
                  </>
                )}
                {item.kind === "notes" && (
                  <>
                    {item.chat_id && (
                      <Button size="sm" asChild>
                        <Link
                          to={"/c/" + item.chat_id}
                          aria-label={`Open notes from ${item.text}`}
                        >
                          Open
                        </Link>
                      </Button>
                    )}
                    {item.message_id && !item.failed && (
                      <Button
                        size="sm"
                        variant="outline"
                        disabled={disabled}
                        aria-label={`Save notes from ${item.text} to your Library`}
                        onClick={() =>
                          void act(
                            item,
                            async () => {
                              try {
                                await api("/library/save", {
                                  message_id: item.message_id,
                                });
                              } catch (error) {
                                // Saved before: the notes are filed all the same.
                                if (!(
                                  error instanceof ApiError &&
                                  error.code === "document_duplicate"
                                ))
                                  throw error;
                              }
                              await api(`/notes/${item.id}/seen`, {});
                            },
                            DONE.filed,
                          )
                        }
                      >
                        Save to Library
                      </Button>
                    )}
                    <Button
                      size="sm"
                      variant="ghost"
                      disabled={disabled}
                      aria-label={`Dismiss notes from ${item.text}`}
                      onClick={() =>
                        void act(
                          item,
                          () => api(`/notes/${item.id}/seen`, {}),
                          DONE.dismiss,
                        )
                      }
                    >
                      Dismiss
                    </Button>
                  </>
                )}
              </div>
            </li>
          );
        })}
        {items.length > FIRST && (
          <li className="waiting-more">
            <Button
              variant="ghost"
              size="sm"
              aria-expanded={open}
              onClick={() => setOpen(!open)}
            >
              {open
                ? "Show fewer"
                : `Show all ${items.length.toLocaleString()}`}
            </Button>
          </li>
        )}
      </ul>
    </section>
  );
}
