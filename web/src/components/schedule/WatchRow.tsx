import { useEffect, useState } from "react";
import { BellRing, ChevronRight, Eye, Pencil, Trash2 } from "lucide-react";
import { Link } from "react-router";
import { AtelierMark } from "@/components/chat/AtelierMark";
import { Button } from "@/components/ui/button";
import {
  Collapsible,
  CollapsibleContent,
  CollapsibleTrigger,
} from "@/components/ui/collapsible";
import { Switch } from "@/components/ui/switch";
import { editTask } from "@/hooks/useRoutines";
import { useTaskActions } from "@/hooks/useTasks";
import { isDone, momentLabel } from "@/lib/routines";
import { agoLabel, everyLabel, whereLabel, type Watch } from "@/lib/watches";
import { useRuns } from "@/stores/runs";

const capital = (text: string) => text.charAt(0).toUpperCase() + text.slice(1);

/** One watch on the Scheduled page: what it saw last and when; opened, what it's asked, where
 * it looks and what it has told. */
export function WatchRow({
  task,
  now,
  open,
  onOpenChange,
}: {
  task: Watch;
  now: Date;
  open: boolean;
  onOpenChange: (open: boolean) => void;
}) {
  const actions = useTaskActions();
  const { watch } = task;
  // The switch answers at once; the list follows when the server has.
  const [wanted, setWanted] = useState<boolean>();
  useEffect(() => setWanted(undefined), [task.enabled]);
  const live = useRuns((state) =>
    Object.values(state.runs).some(
      (run) =>
        run.chatId === task.chat_id &&
        run.stage !== "done" &&
        !!run.message.watch,
    ),
  );
  const on = wanted ?? task.enabled;
  const looking = live || watch.looking;
  const alert = watch.alert;
  const Icon = alert ? BellRing : Eye;
  const state = watch.problem
    ? `Couldn't look: ${watch.problem}`
    : watch.now || (watch.checked_at ? "Nothing yet" : "Hasn't looked yet");
  const when = !on
    ? isDone(task)
      ? "Done"
      : "Paused"
    : watch.checked_at
      ? agoLabel(watch.checked_at, now)
      : "";
  return (
    <Collapsible
      asChild
      open={open}
      onOpenChange={onOpenChange}
      data-slot="scheduled-watch"
    >
      <li className="task watch" data-on={on || undefined}>
        <div className="task-line">
          <CollapsibleTrigger className="task-open">
            <span className="watch-icon" data-alert={!!alert || undefined}>
              <Icon aria-hidden />
            </span>
            <span className="task-text">
              <span className="task-title">{watch.title}</span>
              <span
                className="task-meta"
                data-failed={(!!watch.problem && !looking) || undefined}
                data-alert={(!!alert && !looking) || undefined}
              >
                {looking ? (
                  <span className="task-running">
                    <AtelierMark think />
                    Looking now
                  </span>
                ) : alert ? (
                  `${alert.head} · ${agoLabel(alert.at, now)}`
                ) : (
                  [state, when].filter(Boolean).join(" · ")
                )}
              </span>
            </span>
          </CollapsibleTrigger>
          <Switch
            aria-label={`Watch for ${watch.title}`}
            checked={on}
            onCheckedChange={(next) => {
              setWanted(next);
              void actions.toggle(task).then((worked) => {
                if (!worked) setWanted(undefined);
              });
            }}
          />
        </div>
        <CollapsibleContent>
          <WatchDetails task={task} now={now} looking={!!looking} />
        </CollapsibleContent>
      </li>
    </Collapsible>
  );
}

function WatchDetails({
  task,
  now,
  looking,
}: {
  task: Watch;
  now: Date;
  looking: boolean;
}) {
  const actions = useTaskActions();
  const { watch } = task;
  const said = (task.runs ?? []).filter((run) => run.message_id);
  return (
    <div className="task-more">
      <p className="task-asks">“{watch.what}”</p>
      <p className="watch-facts">
        {watch.url ? (
          <a href={watch.url} target="_blank" rel="noreferrer">
            {whereLabel(watch.url)}
          </a>
        ) : (
          <span>{whereLabel(null)}</span>
        )}
        <span>{everyLabel(task.schedule.every ?? 60)}</span>
        {watch.once && <span>Tells you once</span>}
        {watch.alert && watch.now && <span>Now: {watch.now}</span>}
      </p>
      {said.length > 0 && (
        <ul
          className="task-runs"
          aria-label={`What the watch for ${watch.title} said`}
        >
          {said.map((run) => (
            <li key={run.id}>
              <Link to={`/c/${task.chat_id}#m-${run.message_id}`}>
                <span>{capital(momentLabel(run.started_at, now))}</span>
                <small data-status={run.status}>
                  {run.detail ||
                    (run.status === "error" ? "Didn't finish" : "First look")}
                </small>
                <ChevronRight aria-hidden />
              </Link>
            </li>
          ))}
        </ul>
      )}
      <div className="task-actions">
        <Button
          size="sm"
          variant="outline"
          disabled={looking}
          onClick={() => void actions.look(task)}
        >
          <Eye aria-hidden />
          Look now
        </Button>
        <Button size="sm" variant="outline" onClick={() => editTask(task)}>
          <Pencil aria-hidden />
          Edit
        </Button>
        <Button size="sm" variant="outline" asChild>
          <Link to={"/c/" + task.chat_id}>Open chat</Link>
        </Button>
        <Button
          size="sm"
          variant="ghost"
          className="task-remove"
          aria-label={`Stop watching for ${watch.title}`}
          onClick={() => void actions.remove(task)}
        >
          <Trash2 aria-hidden />
        </Button>
      </div>
    </div>
  );
}
