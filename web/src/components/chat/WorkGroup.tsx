import { useEffect, useId, useMemo, useRef, useState } from "react";
import { ChevronRight } from "lucide-react";
import { SheetHead } from "@/components/app/SheetHead";
import { Button } from "@/components/ui/button";
import { Collapsible, CollapsibleContent } from "@/components/ui/collapsible";
import {
  Drawer,
  DrawerContent,
  DrawerDescription,
  DrawerTitle,
} from "@/components/ui/drawer";
import { useActivityClock } from "@/hooks/useActivityClock";
import { useMediaQuery } from "@/hooks/useMediaQuery";
import type { Source } from "@/lib/api";
import { focusBack } from "@/lib/focus-back";
import { paletteById } from "@/lib/palettes";
import { statusSequence, type WorkingPhase } from "@/lib/status-words";
import { took, workNow, workSummary, type WorkItem } from "@/lib/work";
import { useUI } from "@/stores/ui";
import { AtelierMark } from "./AtelierMark";
import { WorkSteps } from "./WorkSteps";

/** The words on the line. New words push the old ones out; while it works, a light runs
 * through them. */
export function WorkLabel({ text, live }: { text: string; live: boolean }) {
  const previous = useRef(text);
  const [outgoing, setOutgoing] = useState<string>();
  useEffect(() => {
    if (previous.current === text) return;
    setOutgoing(previous.current);
    previous.current = text;
    const timer = setTimeout(() => setOutgoing(undefined), 120);
    return () => clearTimeout(timer);
  }, [text]);
  return (
    <span className="work-label" data-live={live || undefined}>
      {outgoing && outgoing !== text && (
        <span className="word-out" aria-hidden>
          {outgoing}
        </span>
      )}
      <span className="word-in" key={text}>
        {text}
      </span>
      {live && (
        <span className="work-shine" aria-hidden>
          <span>{text}</span>
        </span>
      )}
    </span>
  );
}

/** One stretch of thinking and steps, as a single line: what it's doing now, with the
 * moving mark and the time, or what it did. A tap shows how, in a sheet on a phone and
 * right below on a computer. */
export function WorkGroup({
  id,
  items,
  live = false,
  phase,
  began,
  thinkingFrom,
  sources = [],
  onAnswerNow,
  onStop,
}: {
  id: string;
  items: WorkItem[];
  live?: boolean;
  /** What the answer is waiting for, while it's live. */
  phase?: WorkingPhase | null;
  /** When the answer began: the time on the line. */
  began: number;
  /** When it began thinking, if that's known from before this page was open. */
  thinkingFrom?: number;
  sources?: Source[];
  onAnswerNow?: () => void;
  onStop?: () => void;
}) {
  const phone = useMediaQuery("(max-width: 639px)");
  const [open, setOpen] = useState(false);
  // The sheet is made the first time it's wanted: a long chat has a line in every answer.
  const [wanted, setWanted] = useState(false);
  const [asked, setAsked] = useState(false);
  const details = useId();
  const button = useRef<HTMLButtonElement>(null);
  const playful =
    useUI((s) => s.statusWords === "playful") && phase?.kind === "working";
  const clock = useActivityClock(live, began, playful);
  const paletteWords = useUI((s) => paletteById(s.palette).words);
  const words = useMemo(
    () => statusSequence(id, paletteWords ?? undefined),
    [id, paletteWords],
  );
  // How long it has been thinking, not searching or waiting.
  const thinking = live && phase?.kind === "thinking";
  const [since, setSince] = useState<number>();
  useEffect(() => setSince(thinking ? Date.now() : undefined), [thinking]);
  const thoughtFor =
    began + clock.elapsed * 1000 - (thinkingFrom ?? since ?? Infinity);
  // The mark leaves the line a moment after the work is done.
  const [mark, setMark] = useState(live);
  useEffect(() => {
    if (live) {
      setMark(true);
      return;
    }
    const timer = setTimeout(() => setMark(false), 240);
    return () => clearTimeout(timer);
  }, [live]);
  const now = live ? workNow(items) : undefined;
  const label = !live
    ? workSummary(items)
    : (now ??
      (playful ? words[clock.index % words.length]! : phase?.label) ??
      "Working");
  const line = (
    <>
      <span className="work-mark" data-on={live || undefined} aria-hidden>
        {mark && <AtelierMark think={thinking} />}
      </span>
      <WorkLabel text={label} live={live} />
      {live && clock.elapsed >= 3 && (
        <span className="work-time" aria-hidden>
          {took(clock.elapsed * 1000)}
        </span>
      )}
      {items.length > 0 && (
        <ChevronRight className="work-chevron" aria-hidden />
      )}
    </>
  );
  const steps = <WorkSteps items={items} sources={sources} phone={phone} />;
  return (
    <Collapsible
      open={open && !phone}
      className="work-group"
      data-slot="work-group"
      data-live={live || undefined}
      data-phase={live ? phase?.kind : undefined}
    >
      {live && (
        <span role="status" className="sr-only">
          {phase?.announcement ?? ""}
        </span>
      )}
      <div className="work-line" data-slot={live ? "working-line" : undefined}>
        {items.length ? (
          <button
            ref={button}
            type="button"
            className="work-toggle"
            aria-expanded={open}
            aria-controls={open && !phone ? details : undefined}
            aria-haspopup={phone ? "dialog" : undefined}
            onClick={() => {
              setWanted(true);
              setOpen(!open);
            }}
          >
            {line}
          </button>
        ) : (
          <div className="work-toggle">{line}</div>
        )}
        {live && onAnswerNow && !asked && clock.elapsed >= 3 && (
          <Button
            type="button"
            variant="ghost"
            className="work-answer"
            onClick={() => {
              setAsked(true);
              onAnswerNow();
            }}
          >
            Answer now
          </Button>
        )}
      </div>
      {phone ? (
        wanted && (
          <Drawer open={open} onOpenChange={setOpen}>
            <DrawerContent
              className="drawer-sheet work-sheet"
              onCloseAutoFocus={focusBack(button)}
            >
              <SheetHead
                onClose={() => setOpen(false)}
                closeLabel="Close the details"
              >
                <DrawerTitle>
                  {live ? "What it’s doing" : "How it got there"}
                </DrawerTitle>
                <DrawerDescription className="sr-only">
                  {label}
                </DrawerDescription>
              </SheetHead>
              <div className="work-sheet-body">{steps}</div>
            </DrawerContent>
          </Drawer>
        )
      ) : (
        <CollapsibleContent id={details} className="work-details">
          {steps}
        </CollapsibleContent>
      )}
      {thinking && !now && thoughtFor >= 60_000 && (
        <div className="work-patience" data-testid="long-thinking">
          <p role="status">
            Still thinking after a minute. More thinking does not guarantee a
            better answer. You can stop this reply and choose a lower level
            beside the model’s name for your next message.
          </p>
          {onStop && (
            <Button variant="outline" size="sm" onClick={onStop}>
              Stop reply
            </Button>
          )}
        </div>
      )}
    </Collapsible>
  );
}
