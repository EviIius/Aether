import { AlarmClock } from "lucide-react";
import { Button } from "@/components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { describeSchedule, nextRunLabel, type Routine } from "@/lib/routines";

/** The schedule of a routine chat, in its header, with the routine's actions. */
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
  return (
    <DropdownMenu modal={false}>
      <DropdownMenuTrigger asChild>
        <Button
          variant="ghost"
          data-slot="routine-chip"
          data-paused={!routine.enabled || undefined}
          aria-label={`Routine: ${schedule}${routine.enabled ? "" : ", paused"}`}
          className="min-h-11 shrink-0 gap-1.5 px-2 text-xs text-fg-2"
        >
          <AlarmClock aria-hidden className="size-4" />
          <span className="hidden sm:inline">
            {routine.enabled ? schedule : "Paused"}
          </span>
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end">
        <DropdownMenuLabel className="font-normal">
          <span className="block text-sm">{schedule}</span>
          <span className="block text-xs text-fg-3">
            {nextRunLabel(routine.enabled ? routine.next_run_at : null)}
          </span>
        </DropdownMenuLabel>
        <DropdownMenuSeparator />
        <DropdownMenuItem onSelect={onRunNow}>Run now</DropdownMenuItem>
        <DropdownMenuItem onSelect={onToggle}>
          {routine.enabled ? "Pause" : "Resume"}
        </DropdownMenuItem>
        <DropdownMenuItem onSelect={onEdit}>Edit routine…</DropdownMenuItem>
        <DropdownMenuSeparator />
        <DropdownMenuItem variant="destructive" onSelect={onRemove}>
          Remove routine
        </DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}
