import { CalendarClock, X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { describeSchedule, type When } from "@/lib/routines";

/** Shown when the user's last message asked for something later: a repeat ("every weekday at
 * 7, …") or a reminder ("remind me tomorrow at 9 to …"). */
export function RoutineOffer({
  schedule,
  prompt,
  onSetUp,
  onDismiss,
}: {
  schedule: When;
  prompt: string;
  onSetUp: () => void;
  onDismiss: () => void;
}) {
  return (
    <div
      data-slot="routine-offer"
      role="region"
      aria-label={`Schedule this: ${prompt}`}
      className="mx-auto mb-2 flex w-full max-w-[var(--thread-w)] flex-wrap items-center gap-2 rounded-lg border border-line bg-surface-2 px-3 py-2 text-sm"
    >
      <CalendarClock className="size-4 shrink-0 text-fg-2" aria-hidden />
      <p className="min-w-0 flex-1 basis-48">
        {schedule.date ? "Do this then?" : "Repeat this?"}{" "}
        <span className="text-fg-2">
          {describeSchedule(schedule)} · “{prompt}”
        </span>
      </p>
      <div className="ml-auto flex shrink-0 gap-1">
        <Button size="sm" className="min-h-9" onClick={onSetUp}>
          Schedule it
        </Button>
        <Button
          size="sm"
          variant="ghost"
          className="min-h-9 min-w-9 px-2"
          aria-label="Not now"
          onClick={onDismiss}
        >
          <X className="size-4" />
        </Button>
      </div>
    </div>
  );
}
