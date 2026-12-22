import { useEffect, useId, useRef, useState, type ReactNode } from "react";
import { useQuery } from "@tanstack/react-query";
import {
  AudioLines,
  Bell,
  ChevronRight,
  DatabaseBackup,
  Eye,
  Globe,
  Newspaper,
  NotebookText,
  Pencil,
  Play,
  Plus,
  RotateCcw,
  Rss,
  Sunrise,
  Trash2,
  type LucideIcon,
} from "lucide-react";
import { Link } from "react-router";
import { AtelierMark } from "@/components/chat/AtelierMark";
import { Button } from "@/components/ui/button";
import {
  Collapsible,
  CollapsibleContent,
  CollapsibleTrigger,
} from "@/components/ui/collapsible";
import { Loading } from "@/components/ui/loading";
import { Switch } from "@/components/ui/switch";
import { editTask, pace } from "@/hooks/useRoutines";
import { useTaskActions } from "@/hooks/useTasks";
import { api } from "@/lib/api";
import type { Brief } from "@/lib/brief";
import { glide } from "@/lib/glide";
import {
  EVERY_DAY,
  WEEKDAYS,
  agenda,
  clockTime,
  dateKey,
  dayName,
  daysAway,
  describeDays,
  isDone,
  momentLabel,
  runCopy,
  timeOf,
  type BackgroundTask,
  type Routine,
} from "@/lib/routines";
import { watchList } from "@/lib/watches";
import { openSchedule, type Opening } from "@/stores/scheduling";
import { useRuns } from "@/stores/runs";
import { useUI } from "@/stores/ui";
import { WatchRow } from "./WatchRow";

const capital = (text: string) => text.charAt(0).toUpperCase() + text.slice(1);
const tomorrow = () => {
  const day = new Date();
  day.setDate(day.getDate() + 1);
  return dateKey(day);
};

/** Ways to start: a task that's nearly filled in. */
const IDEAS: {
  title: string;
  detail: string;
  Icon: LucideIcon;
  opening: () => Opening;
}[] = [
  {
    title: "Tell me when it happens",
    detail: "Back in stock, a lower price, a new date, or news on something",
    Icon: Eye,
    opening: () => ({ kind: "watch" }),
  },
  {
    title: "News on one topic",
    detail: "What's new, with its sources, as often as you like",
    Icon: Newspaper,
    opening: () => ({
      kind: "task",
      prompt: "Tell me what's new about ",
      when: { days: WEEKDAYS, time: "08:00" },
    }),
  },
  {
    title: "The week in your recordings",
    detail: "Decisions, open questions and what's due, on Fridays",
    Icon: AudioLines,
    opening: () => ({
      kind: "task",
      prompt:
        "Go through this week's recordings and list the decisions, the open questions and what's due next week, each with the recording it comes from.",
      when: { days: [4], time: "16:00" },
      web: false,
    }),
  },
  {
    title: "A reminder",
    detail: "Once, on the day and at the time you say",
    Icon: Bell,
    opening: () => ({
      kind: "task",
      prompt: "Remind me to ",
      when: { days: [], date: tomorrow(), time: "09:00" },
      web: false,
    }),
  },
  {
    title: "Something else",
    detail: "Anything you'd ask in a chat",
    Icon: Plus,
    opening: () => ({
      kind: "task",
      when: { days: EVERY_DAY, time: "08:00" },
    }),
  },
];

/** What a task did last, or is doing. */
function lastLine(task: Routine, now: Date) {
  const last = task.runs?.[0];
  if (task.last_status === "running" || last?.status === "running")
    return "Running now";
  if (!last && !task.last_run_at) return "Hasn't run yet";
  // The time stands at the start of the row; here the day is enough.
  const day = dayName(
    last?.scheduled_for ?? last?.started_at ?? task.last_run_at!,
    now,
  );
  const status = last?.status ?? task.last_status;
  if (status === "error")
    return task.retrying && task.next_run_at
      ? `Didn't finish. Trying again at ${timeOf(task.next_run_at)}`
      : `Didn't finish ${day}`;
  if (status === "skipped") return `Skipped ${day}`;
  if (status === "stopped") return `Stopped ${day}`;
  return `Ran ${day}`;
}

function Task({
  task,
  now,
  open,
  lead,
  onOpenChange,
}: {
  task: Routine;
  now: Date;
  open: boolean;
  /** It's the one that moves: it glides over the others. */
  lead: boolean;
  onOpenChange: (open: boolean) => void;
}) {
  const actions = useTaskActions();
  // The switch answers at once; the list follows when the server has.
  const [wanted, setWanted] = useState<boolean>();
  useEffect(() => setWanted(undefined), [task.enabled]);
  const live = useRuns((state) =>
    Object.values(state.runs).some(
      (run) => run.chatId === task.chat_id && run.stage !== "done",
    ),
  );
  const on = wanted ?? task.enabled;
  const done = isDone(task);
  const running = live || task.last_status === "running";
  const failed = !running && task.last_status === "error";
  const at = task.next_run_at ?? (done ? task.last_run_at : null);
  const time = at ? timeOf(at) : clockTime(task.schedule.time);
  const [clock, half] = time.split(/\s+(?=[AP]M$)/i);
  return (
    <Collapsible
      asChild
      open={open}
      onOpenChange={onOpenChange}
      data-slot="scheduled-task"
    >
      <li
        className="task"
        data-on={on || undefined}
        style={{
          viewTransitionName: `task-${task.id.replace(/\W/g, "")}`,
          viewTransitionClass: lead ? "lead" : undefined,
        }}
      >
        <div className="task-line">
          <CollapsibleTrigger className="task-open">
            <span className="task-time">
              {clock}
              {half && <small>{half}</small>}
            </span>
            <span className="task-text">
              <span className="task-title">{task.chat_title}</span>
              <span className="task-meta" data-failed={failed || undefined}>
                {running ? (
                  <span className="task-running">
                    <AtelierMark think />
                    Running now
                  </span>
                ) : (
                  [
                    describeDays(task.schedule),
                    // Under "Later" the heading doesn't say which day.
                    task.next_run_at &&
                      daysAway(new Date(task.next_run_at), now) >= 7 &&
                      dayName(task.next_run_at, now),
                    lastLine(task, now),
                  ]
                    .filter(Boolean)
                    .join(" · ")
                )}
              </span>
            </span>
          </CollapsibleTrigger>
          {!done && (
            <Switch
              aria-label={`${task.chat_title} on schedule`}
              checked={on}
              onCheckedChange={(next) => {
                setWanted(next);
                void actions.toggle(task).then((worked) => {
                  if (!worked) setWanted(undefined);
                });
              }}
            />
          )}
        </div>
        <CollapsibleContent>
          <TaskDetails task={task} now={now} running={running} />
        </CollapsibleContent>
      </li>
    </Collapsible>
  );
}

function TaskDetails({
  task,
  now,
  running,
}: {
  task: Routine;
  now: Date;
  running: boolean;
}) {
  const actions = useTaskActions();
  const done = isDone(task);
  const runs = task.runs ?? [];
  const brief = task.brief;
  return (
    <div className="task-more">
      {brief ? (
        <p className="task-asks">
          {[...(brief.topics ?? []), brief.place && `Weather in ${brief.place}`]
            .filter(Boolean)
            .join(" · ")}
        </p>
      ) : (
        <p className="task-asks">“{task.prompt}”</p>
      )}
      {runs.length > 0 && (
        <ul
          className="task-runs"
          aria-label={`Past runs of ${task.chat_title}`}
        >
          {runs.map((run) => {
            const label = (
              <>
                <span>
                  {capital(
                    momentLabel(run.scheduled_for ?? run.started_at, now),
                  )}
                </span>
                <small data-status={run.status}>{runCopy(run)}</small>
              </>
            );
            return (
              <li key={run.id}>
                {run.message_id ? (
                  <Link to={`/c/${task.chat_id}#m-${run.message_id}`}>
                    {label}
                    <ChevronRight aria-hidden />
                  </Link>
                ) : (
                  <span>{label}</span>
                )}
              </li>
            );
          })}
        </ul>
      )}
      <div className="task-actions">
        {!done && (
          <Button
            size="sm"
            variant="outline"
            disabled={running}
            onClick={() => void actions.runNow(task)}
          >
            <Play aria-hidden />
            Run now
          </Button>
        )}
        <Button size="sm" variant="outline" onClick={() => editTask(task)}>
          {done ? <RotateCcw aria-hidden /> : <Pencil aria-hidden />}
          {done ? "Do it again" : "Edit"}
        </Button>
        <Button size="sm" variant="outline" asChild>
          <Link to={"/c/" + task.chat_id}>Open chat</Link>
        </Button>
        <Button
          size="sm"
          variant="ghost"
          className="task-remove"
          aria-label={
            task.kind === "brief"
              ? "Stop the daily brief"
              : `Remove ${task.chat_title}`
          }
          onClick={() => void actions.remove(task)}
        >
          <Trash2 aria-hidden />
        </Button>
      </div>
    </div>
  );
}

const OTHERS: Record<
  BackgroundTask["kind"],
  { Icon: LucideIcon; pane: string }
> = {
  site: { Icon: Globe, pane: "Library" },
  feed: { Icon: Rss, pane: "Library" },
  backup: { Icon: DatabaseBackup, pane: "Data" },
  notes: { Icon: NotebookText, pane: "Meeting notes" },
};

function Other({ task, now }: { task: BackgroundTask; now: Date }) {
  const { Icon, pane } = OTHERS[task.kind];
  const facts =
    task.state === "off"
      ? ["Off"]
      : task.state === "running"
        ? ["Reading now"]
        : task.state === "failed"
          ? [task.detail || "Didn't finish"]
          : [
              task.every,
              task.detail,
              task.last_run_at && `Last ${momentLabel(task.last_run_at, now)}`,
            ];
  return (
    <li>
      <button
        type="button"
        className="other"
        onClick={() =>
          useUI.getState().set({ settings: true, settingsPane: pane })
        }
      >
        <Icon aria-hidden />
        <span className="task-text">
          <span className="task-title">{task.title}</span>
          <span
            className="task-meta"
            data-failed={task.state === "failed" || undefined}
          >
            {facts.filter(Boolean).join(" · ")}
          </span>
        </span>
        <ChevronRight aria-hidden />
      </button>
    </li>
  );
}

function Ideas({ brief, first }: { brief: boolean; first: boolean }) {
  const id = useId();
  return (
    <section aria-labelledby={id}>
      <h2 id={id} className="task-day">
        {first ? "Start with one of these" : "Add another"}
      </h2>
      {brief && (
        <button
          type="button"
          className="idea-brief"
          onClick={() => openSchedule({ kind: "brief" })}
        >
          <span className="idea-brief-art" aria-hidden>
            <Sunrise />
          </span>
          <span className="task-text">
            <span className="task-title">Daily brief</span>
            <span className="idea-detail">
              The weather and the news you follow, waiting on Home when you get
              up
            </span>
          </span>
          <span className="idea-go">Set up</span>
        </button>
      )}
      <ul className="task-list">
        {IDEAS.map(({ title, detail, Icon, opening }) => (
          <li key={title}>
            <button
              type="button"
              className="other"
              onClick={() => openSchedule(opening())}
            >
              <Icon aria-hidden />
              <span className="task-text">
                <span className="task-title">{title}</span>
                <span className="idea-detail">{detail}</span>
              </span>
              <ChevronRight aria-hidden />
            </button>
          </li>
        ))}
      </ul>
    </section>
  );
}

/** What decides where a task stands on the page: when this changes, its row moves. */
const places = (tasks: Routine[]) =>
  new Map(tasks.map((task) => [task.id, `${task.enabled}${task.next_run_at}`]));

/** The tasks as shown: when one moves to another day, or to Off, its row glides there. */
function useGliding(tasks: Routine[] | undefined) {
  const [shown, setShown] = useState<{ tasks?: Routine[]; moving: string[] }>({
    tasks,
    moving: [],
  });
  const before = useRef(places(tasks ?? []));
  useEffect(() => {
    if (!tasks) return;
    const was = before.current;
    const next = places(tasks);
    before.current = next;
    const moving = [...next.keys()].filter(
      (id) => next.get(id) !== was.get(id),
    );
    const change = () => setShown({ tasks, moving });
    if (was.size && (moving.length || next.size !== was.size)) glide(change);
    else change();
  }, [tasks]);
  return { ...shown, tasks: shown.tasks ?? tasks };
}

/** Scheduled: everything Aether does on its own, in the order it comes up; each task opens
 * in place on what it asks and how its last runs went. */
export function ScheduledPage({
  preview,
}: {
  /** Only for /design: what to show instead of asking the server. */
  preview?: {
    tasks: Routine[];
    others: BackgroundTask[];
    now: Date;
    open?: string;
    /** Two pages stand on one there; each region needs its own name. */
    label?: string;
  };
}) {
  const tasks = useQuery({
    queryKey: ["routines"],
    queryFn: () => api<Routine[]>("/routines"),
    enabled: !preview,
    refetchInterval: pace,
  });
  const others = useQuery({
    queryKey: ["background"],
    queryFn: () => api<BackgroundTask[]>("/background"),
    enabled: !preview,
    refetchInterval: 60_000,
  });
  // So the brief's sheet opens at once.
  useQuery({
    queryKey: ["brief"],
    queryFn: () => api<Brief>("/brief"),
    enabled: !preview,
  });
  const now = preview?.now ?? new Date();
  // Kept here: a task that moves to another day stays open.
  const [open, setOpen] = useState<string[]>(
    preview?.open ? [preview.open] : [],
  );
  const { tasks: shown, moving } = useGliding(preview?.tasks ?? tasks.data);
  const days = shown ? agenda(shown, now) : [];
  const watches = watchList(shown ?? []);
  const toggled = (id: string) => (next: boolean) =>
    setOpen((ids) => (next ? [...ids, id] : ids.filter((one) => one !== id)));
  const running = preview?.others ?? others.data ?? [];
  const page = (children: ReactNode) => (
    <section className="scheduled" aria-label={preview?.label ?? "Scheduled"}>
      <div className="scheduled-column">
        <header className="scheduled-head">
          <h1>Scheduled</h1>
          <Button
            onClick={() =>
              openSchedule({
                kind: "task",
                when: undefined,
              })
            }
          >
            <Plus aria-hidden />
            New task
          </Button>
          <p>
            What Aether does on its own. Each answer lands in its chat, and on
            your phone if notifications are on.
          </p>
        </header>
        {children}
      </div>
    </section>
  );
  if (!shown)
    return page(
      tasks.isError ? (
        <p className="scheduled-empty">
          Couldn't load your tasks.{" "}
          <button type="button" onClick={() => void tasks.refetch()}>
            Try again
          </button>
        </p>
      ) : (
        <Loading label="Loading your tasks…" />
      ),
    );
  return page(
    <>
      {days.map(({ label, tasks }) => (
        <section key={label} aria-label={label}>
          <h2
            className="task-day"
            style={{ viewTransitionName: `day-${label.replace(/\W/g, "")}` }}
          >
            {label}
          </h2>
          <ul className="task-list">
            {tasks.map((task) => (
              <Task
                key={task.id}
                task={task}
                now={now}
                lead={moving.includes(task.id)}
                open={open.includes(task.id)}
                onOpenChange={toggled(task.id)}
              />
            ))}
          </ul>
        </section>
      ))}
      {watches.length > 0 && (
        <section aria-label="Watching">
          <h2 className="task-day">Watching</h2>
          <ul className="task-list">
            {watches.map((task) => (
              <WatchRow
                key={task.id}
                task={task}
                now={now}
                open={open.includes(task.id)}
                onOpenChange={toggled(task.id)}
              />
            ))}
          </ul>
        </section>
      )}
      <Ideas
        brief={!shown.some((task) => task.kind === "brief")}
        first={!shown.length}
      />
      {running.length > 0 && (
        <section aria-label="Also by itself">
          <h2 className="task-day">Also by itself</h2>
          <ul className="task-list">
            {running.map((task) => (
              <Other key={task.id} task={task} now={now} />
            ))}
          </ul>
        </section>
      )}
    </>,
  );
}

export default ScheduledPage;
