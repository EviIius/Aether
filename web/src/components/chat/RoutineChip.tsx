import { CalendarClock, Eye } from "lucide-react";
import { Link } from "react-router";
import { Button } from "@/components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import {
  describeSchedule,
  isDone,
  nextRunLabel,
  type Routine,
} from "@/lib/routines";
import { agoLabel, everyLabel, isWatch } from "@/lib/watches";

/** When a scheduled chat runs, in its header, with what can be done about it. */
export function RoutineChip({
  routine,
  onRunNow,
  onToggle,
  onEdit,
  onRemove,
}: {
  routine: Routine;
  onRunNow: () => void;
  onToggle: () => void;
  onEdit: () => void;
  onRemove: () => void;
}) {
  const watch = isWatch(routine) ? routine.watch : null;
  const schedule = watch
    ? everyLabel(routine.schedule.every ?? 60)
    : describeSchedule(routine.schedule);
  const done = isDone(routine);
  const state = routine.enabled ? "" : done ? ", done" : ", paused";
  const Icon = watch ? Eye : CalendarClock;
  return (
    <DropdownMenu modal={false}>
      <DropdownMenuTrigger asChild>
        <Button
          variant="ghost"
          data-slot="routine-chip"
          data-paused={!routine.enabled || undefined}
          aria-label={`${watch ? "Watching" : "Scheduled"}: ${schedule}${state}`}
          className="min-h-11 shrink-0 gap-1.5 px-2 text-xs text-fg-2"
        >
          <Icon aria-hidden className="size-4" />
          <span className="hidden sm:inline">
            {routine.enabled ? schedule : done ? "Done" : "Paused"}
          </span>
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end">
        <DropdownMenuLabel className="font-normal">
          <span className="block text-sm">
            {(watch && (watch.problem ? "Couldn't look" : watch.now)) ||
              schedule}
          </span>
          <span className="block text-xs text-fg-3">
            {watch
              ? watch.looking
                ? "Looking now"
                : watch.checked_at
                  ? `Looked ${agoLabel(watch.checked_at)}`
                  : "Hasn't looked yet"
              : done
                ? "Ran once, as asked"
                : nextRunLabel(routine.enabled ? routine.next_run_at : null)}
          </span>
        </DropdownMenuLabel>
        <DropdownMenuSeparator />
        <DropdownMenuItem onSelect={onRunNow} disabled={!!watch?.looking}>
          {watch ? "Look now" : "Run now"}
        </DropdownMenuItem>
        {(!done || watch) && (
          <DropdownMenuItem onSelect={onToggle}>
            {routine.enabled ? "Pause" : done ? "Watch again" : "Resume"}
          </DropdownMenuItem>
        )}
        <DropdownMenuItem onSelect={onEdit}>
          {watch ? "Edit watch…" : "Edit schedule…"}
        </DropdownMenuItem>
        <DropdownMenuItem asChild>
          <Link to="/scheduled">All scheduled tasks</Link>
        </DropdownMenuItem>
        <DropdownMenuSeparator />
        <DropdownMenuItem variant="destructive" onSelect={onRemove}>
          {routine.kind === "brief"
            ? "Stop the daily brief"
            : watch
              ? "Stop watching"
              : "Remove schedule"}
        </DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}
