import { useEffect, useMemo, useRef, useState } from "react";
import { SheetHead } from "@/components/app/SheetHead";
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
import type { Source } from "@/lib/api";
import { focusBack } from "@/lib/focus-back";
import { clock, momentOf } from "@/lib/meetings";
import { sourceName } from "@/lib/source-name";
import { LeaveSources, SourceCards } from "./SourceCards";
import { SourceIcon } from "./SourceIcon";

/** What a sentence rests on, right behind it: the first source's name, and how many more.
 * On a computer it opens by pointing at it, on a phone as a sheet. In a table, where names
 * would push the columns apart, the site's icon stands for it. */
export function CitationPill({
  sources,
  sentence,
  small = false,
}: {
  sources: Source[];
  sentence: string;
  small?: boolean;
}) {
  const phone = useMediaQuery("(max-width: 639px)");
  const finePointer = useMediaQuery("(hover: hover) and (pointer: fine)");
  const [open, setOpen] = useState(false);
  // An answer has dozens of these: the sheet is made once one is tapped.
  const [wanted, setWanted] = useState(false);
  const button = useRef<HTMLButtonElement>(null);
  const timer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);
  const hover = useRef(false);
  const restoringFocus = useRef(false);
  useEffect(() => () => clearTimeout(timer.current), []);
  const settle = () => {
    clearTimeout(timer.current);
    hover.current = false;
  };
  const enter = () => {
    clearTimeout(timer.current);
    hover.current = true;
    timer.current = setTimeout(() => setOpen(true), 150);
  };
  const leave = () => {
    clearTimeout(timer.current);
    if (hover.current) timer.current = setTimeout(() => setOpen(false), 200);
  };
  const first = sources[0];
  // Of a recording, the minute is what tells one mark from the next.
  const moment = useMemo(
    () =>
      first?.kind === "recording" ? momentOf(first, sentence).moment : null,
    [first, sentence],
  );
  if (!first) return null;
  const cards = (
    <LeaveSources.Provider
      value={() => {
        settle();
        setOpen(false);
      }}
    >
      <SourceCards sources={sources} sentence={sentence} />
    </LeaveSources.Provider>
  );
  const name = sourceName(first);
  const label = `View source: ${sources.map((s) => s.title).join("; ")}${
    first.title.includes(name) ? "" : ` (${name})`
  }`;
  const words = (
    <>
      {small ? <SourceIcon source={first} /> : <span>{name}</span>}
      {moment && <time>{clock(moment.at)}</time>}
      {sources.length > 1 && <small>+{sources.length - 1}</small>}
    </>
  );
  if (phone)
    return (
      <>
        <button
          ref={button}
          type="button"
          className="citation-pill"
          data-small={small || undefined}
          aria-label={label}
          aria-haspopup="dialog"
          aria-expanded={open}
          onClick={() => {
            setWanted(true);
            setOpen(true);
          }}
        >
          {words}
        </button>
        {wanted && (
          <Drawer open={open} onOpenChange={setOpen}>
            <DrawerContent
              className="drawer-sheet source-sheet"
              aria-labelledby={undefined}
              aria-label="Citation sources"
              onCloseAutoFocus={focusBack(button)}
            >
              <SheetHead
                onClose={() => setOpen(false)}
                closeLabel="Close citation"
              >
                <DrawerTitle>
                  {sources.length > 1 ? `${sources.length} sources` : "Source"}
                </DrawerTitle>
                <DrawerDescription className="sr-only">
                  What this sentence is based on
                </DrawerDescription>
              </SheetHead>
              {cards}
            </DrawerContent>
          </Drawer>
        )}
      </>
    );
  return (
    <Popover open={open} onOpenChange={setOpen}>
      <PopoverTrigger asChild>
        <button
          ref={button}
          type="button"
          className="citation-pill"
          data-small={small || undefined}
          aria-label={label}
          onClick={(event) => {
            // Already open from pointing at it: the click keeps it open.
            if (open && hover.current) event.preventDefault();
            settle();
          }}
          onPointerEnter={(event) => {
            if (finePointer && event.pointerType === "mouse") enter();
          }}
          onPointerLeave={leave}
          onFocus={() => {
            if (restoringFocus.current) restoringFocus.current = false;
            else if (finePointer) enter();
          }}
          onBlur={(event) => {
            if (
              !(event.relatedTarget instanceof HTMLElement) ||
              !event.relatedTarget.closest('[aria-label="Citation sources"]')
            )
              leave();
          }}
        >
          {words}
        </button>
      </PopoverTrigger>
      <PopoverContent
        aria-label="Citation sources"
        className="source-popover"
        align="start"
        sideOffset={8}
        onKeyDownCapture={(event) => {
          if (event.key !== "Escape") return;
          event.preventDefault();
          event.stopPropagation();
          settle();
          setOpen(false);
        }}
        onOpenAutoFocus={(event) => {
          if (hover.current) event.preventDefault();
        }}
        onCloseAutoFocus={() => {
          settle();
          restoringFocus.current = true;
        }}
        onPointerEnter={() => clearTimeout(timer.current)}
        onPointerLeave={leave}
        onFocusCapture={settle}
      >
        {cards}
      </PopoverContent>
    </Popover>
  );
}
