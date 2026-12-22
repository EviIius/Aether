import type { ReactNode } from "react";
import { CalendarClock, Eye, X, type LucideIcon } from "lucide-react";
import { Button } from "@/components/ui/button";
import { describeSchedule, type When } from "@/lib/routines";

/** Over the message box, after a message that could be more than one answer. */
function Offer({
  Icon,
  label,
  children,
  action,
  onTake,
  onDismiss,
}: {
  Icon: LucideIcon;
  label: string;
  children: ReactNode;
  action: string;
  onTake: () => void;
  onDismiss: () => void;
}) {
  return (
    <div
      data-slot="routine-offer"
      role="region"
      aria-label={label}
      className="mx-auto mb-2 flex w-full max-w-[var(--thread-w)] flex-wrap items-center gap-2 rounded-lg border border-line bg-surface-2 px-3 py-2 text-sm"
    >
      <Icon className="size-4 shrink-0 text-fg-2" aria-hidden />
      <p className="min-w-0 flex-1 basis-48">{children}</p>
      <div className="ml-auto flex shrink-0 gap-1">
        <Button size="sm" className="min-h-9" onClick={onTake}>
          {action}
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
    <Offer
      Icon={CalendarClock}
      label={`Schedule this: ${prompt}`}
      action="Schedule it"
      onTake={onSetUp}
      onDismiss={onDismiss}
    >
      {schedule.date ? "Do this then?" : "Repeat this?"}{" "}
      <span className="text-fg-2">
        {describeSchedule(schedule)} · “{prompt}”
      </span>
    </Offer>
  );
}

/** And when it asked to be told once something happens, but was sent as a question. */
export function WatchOffer({
  onWatch,
  onDismiss,
}: {
  onWatch: () => void;
  onDismiss: () => void;
}) {
  return (
    <Offer
      Icon={Eye}
      label="Watch for this"
      action="Watch"
      onTake={onWatch}
      onDismiss={onDismiss}
    >
      Watch for this?{" "}
      <span className="text-fg-2">
        Aether looks every hour and tells you when it happens.
      </span>
    </Offer>
  );
}
