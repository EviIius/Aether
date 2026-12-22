import { CalendarClock } from "lucide-react";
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
  const schedule = describeSchedule(routine.schedule);
  const done = isDone(routine);
  const state = routine.enabled ? "" : done ? ", done" : ", paused";
  return (
    <DropdownMenu modal={false}>
      <DropdownMenuTrigger asChild>
        <Button
          variant="ghost"
          data-slot="routine-chip"
          data-paused={!routine.enabled || undefined}
          aria-label={`Scheduled: ${schedule}${state}`}
          className="min-h-11 shrink-0 gap-1.5 px-2 text-xs text-fg-2"
        >
          <CalendarClock aria-hidden className="size-4" />
          <span className="hidden sm:inline">
            {routine.enabled ? schedule : done ? "Done" : "Paused"}
          </span>
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end">
        <DropdownMenuLabel className="font-normal">
          <span className="block text-sm">{schedule}</span>
          <span className="block text-xs text-fg-3">
            {done
              ? "Ran once, as asked"
              : nextRunLabel(routine.enabled ? routine.next_run_at : null)}
          </span>
        </DropdownMenuLabel>
        <DropdownMenuSeparator />
        <DropdownMenuItem onSelect={onRunNow}>Run now</DropdownMenuItem>
        {!done && (
          <DropdownMenuItem onSelect={onToggle}>
            {routine.enabled ? "Pause" : "Resume"}
          </DropdownMenuItem>
        )}
        <DropdownMenuItem onSelect={onEdit}>Edit schedule…</DropdownMenuItem>
        <DropdownMenuItem asChild>
          <Link to="/scheduled">All scheduled tasks</Link>
        </DropdownMenuItem>
        <DropdownMenuSeparator />
        <DropdownMenuItem variant="destructive" onSelect={onRemove}>
          {routine.kind === "brief"
            ? "Stop the daily brief"
            : "Remove schedule"}
        </DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}
