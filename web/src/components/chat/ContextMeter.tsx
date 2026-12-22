import { useRef, useState } from "react";
import { SheetHead } from "@/components/app/SheetHead";
import { Button } from "@/components/ui/button";
import {
  Drawer,
  DrawerContent,
  DrawerDescription,
  DrawerTitle,
} from "@/components/ui/drawer";
import {
  Popover,
  PopoverContent,
  PopoverTrigger,
} from "@/components/ui/popover";
import { useMediaQuery } from "@/hooks/useMediaQuery";
import { sizeLabel } from "@/lib/context-sizes";
import { focusBack } from "@/lib/focus-back";

/** The small ring in the message box: how much of what the model can hold this chat fills.
 * Nothing until there's something to show; a tap says it in words and numbers, beside the
 * ring on a computer and as a sheet on a phone. */
export function ContextMeter({
  used,
  total,
  available,
  model,
  room,
  grows,
  onRoom,
  onNewChat,
}: {
  used: number;
  total: number;
  /** What messages can take up, after the answer's share. */
  available: number;
  model?: string;
  /** The next size up this computer has the memory for. */
  room?: number;
  /** Whether the model takes memory only as a chat fills it. */
  grows?: boolean | null;
  onRoom?: (tokens: number) => Promise<unknown>;
  onNewChat?: () => void;
}) {
  const phone = useMediaQuery("(max-width: 639px)");
  const [open, setOpen] = useState(false);
  const [wanted, setWanted] = useState(false);
  const button = useRef<HTMLButtonElement>(null);
  const share = used / total;
  const percent = Math.round(share * 100);
  if (percent < 1) return null;
  const level = share > 1 ? "over" : share >= 0.8 ? "high" : undefined;
  const kept = total - available;
  const ring = (
    <button
      ref={button}
      type="button"
      className="composer-context"
      data-level={level}
      aria-label={`Chat fills ${percent}% of the model's context`}
      {...(phone && {
        "aria-haspopup": "dialog" as const,
        "aria-expanded": open,
        onClick: () => {
          setWanted(true);
          setOpen(true);
        },
      })}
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
  );
  const card = (
    <div className="context-card">
      <p className="context-card-title">
        {level === "over"
          ? "This chat is longer than the model can hold"
          : `This chat fills ${percent}% of what ${model ?? "the model"} can hold`}
      </p>
      <span className="context-card-bar" data-level={level} aria-hidden>
        <i style={{ transform: `scaleX(${Math.min(1, share)})` }} />
        <b style={{ width: `${(kept / total) * 100}%` }} />
      </span>
      {/* The three add up to all it can hold. */}
      <dl className="context-card-parts">
        <div data-part="used">
          <dt>This chat</dt>
          <dd>{used.toLocaleString()}</dd>
        </div>
        <div data-part="left">
          <dt>Left for messages</dt>
          <dd>{Math.max(0, available - used).toLocaleString()}</dd>
        </div>
        <div data-part="kept">
          <dt>Kept for the answer</dt>
          <dd>{kept.toLocaleString()}</dd>
        </div>
      </dl>
      <p className="context-card-note">
        {level && room && onRoom
          ? `With more room nothing is left out. ${grows ? "It takes memory only as the chat fills it, and" : "It takes more memory, and"} a long chat takes a while to read the first time.`
          : level === "over"
            ? "The oldest messages are left out of what it reads."
            : level === "high"
              ? "Long chats answer more slowly, and soon the oldest messages won't fit."
              : `${total.toLocaleString()} tokens in all, about ¾ of a word each.`}
      </p>
      {level && (
        <div className="context-card-actions">
          {room && onRoom && (
            <Button type="button" size="sm" onClick={() => void onRoom(room)}>
              Give it more room: {sizeLabel(room)}
            </Button>
          )}
          {onNewChat && (
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={onNewChat}
            >
              Start a new chat
            </Button>
          )}
        </div>
      )}
    </div>
  );
  if (phone)
    return (
      <>
        {ring}
        {wanted && (
          <Drawer open={open} onOpenChange={setOpen}>
            <DrawerContent
              className="drawer-sheet context-sheet"
              onCloseAutoFocus={focusBack(button)}
            >
              <SheetHead
                onClose={() => setOpen(false)}
                closeLabel="Close context"
              >
                <DrawerTitle>Context</DrawerTitle>
                <DrawerDescription className="sr-only">
                  How much of what the model can hold this chat fills
                </DrawerDescription>
              </SheetHead>
              {card}
            </DrawerContent>
          </Drawer>
        )}
      </>
    );
  return (
    <Popover open={open} onOpenChange={setOpen}>
      <PopoverTrigger asChild>{ring}</PopoverTrigger>
      <PopoverContent
        align="end"
        sideOffset={10}
        aria-label="Context"
        className="context-popover"
      >
        {card}
      </PopoverContent>
    </Popover>
  );
}
