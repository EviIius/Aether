import { useState, type RefObject } from "react";
import { CircleCheck, ChevronLeft, ChevronRight } from "lucide-react";
import { IconButton } from "@/components/app/IconButton";
import { SheetHead } from "@/components/app/SheetHead";
import {
  Drawer,
  DrawerContent,
  DrawerDescription,
  DrawerTitle,
} from "@/components/ui/drawer";
import {
  Popover,
  PopoverAnchor,
  PopoverContent,
} from "@/components/ui/popover";
import { useMediaQuery } from "@/hooks/useMediaQuery";
import type { WordRemark } from "@/lib/files";
import { day, INKS } from "./word";

/** The comment that's open: which one, the words it's about, and whether the button for all of
 * them opened it. */
export type OpenRemark = { index: number; words: HTMLElement; asked: boolean };

/** A comment in a document, with what others answered: beside its words, on a phone as a sheet. */
export function RemarkCard({
  remarks,
  people = [],
  order,
  open,
  button,
  onClose,
  onStep,
}: {
  remarks: WordRemark[];
  people?: string[];
  /** The comments as their words follow each other. */
  order: number[];
  open: OpenRemark | null;
  button: RefObject<HTMLButtonElement | null>;
  onClose: () => void;
  onStep: (index: number) => void;
}) {
  const phone = useMediaQuery("(max-width: 639px)");
  // While it closes, it still shows what it did.
  const [last, setLast] = useState(open);
  if (open && open !== last) setLast(open);
  const shown = open ?? last;
  const remark = shown && remarks[shown.index];
  if (!remark) return null;
  const at = order.indexOf(shown.index);
  const body = (
    <div className="remark">
      <Said remark={remark} people={people} />
      {remark.answers?.map((answer, n) => (
        <Said key={n} remark={answer} people={people} answer />
      ))}
      {remark.done && (
        <p className="remark-done">
          <CircleCheck aria-hidden /> Resolved
        </p>
      )}
    </div>
  );
  const steps = order.length > 1 && at >= 0 && (
    <span className="remark-steps">
      <IconButton
        label="Previous comment"
        onClick={() => onStep(order[(at - 1 + order.length) % order.length]!)}
      >
        <ChevronLeft />
      </IconButton>
      <span aria-live="polite">
        {at + 1} of {order.length}
      </span>
      <IconButton
        label="Next comment"
        onClick={() => onStep(order[(at + 1) % order.length]!)}
      >
        <ChevronRight />
      </IconButton>
    </span>
  );
  if (phone)
    return (
      <Drawer open={!!open} onOpenChange={(yes) => !yes && onClose()}>
        <DrawerContent
          className="drawer-sheet"
          onCloseAutoFocus={(event) => event.preventDefault()}
        >
          <SheetHead onClose={onClose} closeLabel="Close the comment">
            <DrawerTitle>Comment</DrawerTitle>
            <DrawerDescription className="sr-only">
              What was said about these words
            </DrawerDescription>
          </SheetHead>
          {body}
          {steps}
        </DrawerContent>
      </Drawer>
    );
  return (
    <Popover open={!!open} onOpenChange={(yes) => !yes && onClose()}>
      <PopoverAnchor virtualRef={{ current: shown.words }} />
      <PopoverContent
        aria-label="Comment"
        className="remark-card"
        align="start"
        sideOffset={8}
        onOpenAutoFocus={(event) => {
          // The caret stays where the click put it.
          if (!shown.asked) event.preventDefault();
        }}
        onCloseAutoFocus={(event) => {
          event.preventDefault();
          if (shown.asked) button.current?.focus({ preventScroll: true });
        }}
        // Also when the tip of one of its buttons shows, which would only end that.
        onKeyDown={(event) => event.key === "Escape" && onClose()}
      >
        {body}
        {steps}
      </PopoverContent>
    </Popover>
  );
}

function Said({
  remark,
  people,
  answer = false,
}: {
  remark: WordRemark;
  people: string[];
  answer?: boolean;
}) {
  const name = (remark.by !== undefined && people[remark.by]) || "Someone";
  const when = day(remark.when);
  return (
    <article className="remark-said" data-answer={answer || undefined}>
      <span
        className="remark-who"
        data-by={(remark.by ?? 0) % INKS}
        aria-hidden
      >
        {initials(name)}
      </span>
      <header>
        <b>{name}</b>
        {when && <time>{when}</time>}
      </header>
      <p>{remark.text}</p>
    </article>
  );
}

/** The first letters of someone's first and last name. */
export function initials(name: string) {
  const words = name.split(/[\s,.@_-]+/).filter(Boolean);
  const ends = words.length > 1 ? [words[0]!, words.at(-1)!] : words;
  return ends.map((word) => [...word][0]!.toUpperCase()).join("");
}
