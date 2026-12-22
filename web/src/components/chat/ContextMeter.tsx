import { Button } from "@/components/ui/button";
import {
  Popover,
  PopoverContent,
  PopoverTrigger,
} from "@/components/ui/popover";

/** The small ring in the message box: how much of what the model can hold this chat fills.
 * Nothing until there's something to show; a tap says it in words and numbers. */
export function ContextMeter({
  used,
  total,
  available,
  reserve,
  model,
  onNewChat,
}: {
  used: number;
  total: number;
  /** Tokens left for the message after the answer's share. */
  available: number;
  reserve: number;
  model?: string;
  onNewChat?: () => void;
}) {
  const share = used / total;
  const percent = Math.round(share * 100);
  if (percent < 1) return null;
  const level = share > 1 ? "over" : share >= 0.8 ? "high" : undefined;
  return (
    <Popover>
      <PopoverTrigger asChild>
        <button
          type="button"
          className="composer-context"
          data-level={level}
          aria-label={`Chat fills ${percent}% of the model's context`}
        >
          <svg viewBox="0 0 20 20" aria-hidden>
            <circle cx="10" cy="10" r="8" />
            <circle
              cx="10"
              cy="10"
              r="8"
              data-slot="context-ring"
              strokeDasharray={`${Math.min(1, share) * 50.3} 50.3`}
            />
          </svg>
          {/* A number, so a part-filled ring never reads as a spinner. */}
          <span className="composer-context-pct" aria-hidden>
            {percent}%
          </span>
        </button>
      </PopoverTrigger>
      <PopoverContent
        align="end"
        sideOffset={10}
        aria-label="Context"
        className="context-card"
      >
        <p className="context-card-title">
          {level === "over"
            ? "This chat is longer than the model can hold"
            : `This chat fills ${percent}% of what ${model ?? "the model"} can hold`}
        </p>
        <span className="context-card-bar" data-level={level} aria-hidden>
          <i style={{ transform: `scaleX(${Math.min(1, share)})` }} />
        </span>
        <p>
          {used.toLocaleString()} of {total.toLocaleString()} tokens.{" "}
          {Math.max(0, available - used).toLocaleString()} left for messages,{" "}
          {reserve.toLocaleString()} kept for the answer.
        </p>
        {level && (
          <p>
            {level === "over"
              ? "The oldest messages are left out of what it reads."
              : "Long chats answer more slowly, and soon the oldest messages won't fit."}
          </p>
        )}
        {level && onNewChat && (
          <Button type="button" variant="outline" size="sm" onClick={onNewChat}>
            Start a new chat
          </Button>
        )}
      </PopoverContent>
    </Popover>
  );
}
