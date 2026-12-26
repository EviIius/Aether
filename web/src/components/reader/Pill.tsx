import { useRef, useState, type ReactNode } from "react";
import { List, PanelLeft, Search } from "lucide-react";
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
  PopoverContent,
  PopoverTrigger,
} from "@/components/ui/popover";
import { useMediaQuery } from "@/hooks/useMediaQuery";
import { focusBack } from "@/lib/focus-back";

export type Heading = { id: string; level: number; words: string };

/** What there is to go to in a file, asked for when it's opened. */
export type Outline = {
  /** Each heading, with its page where there are pages. */
  headings: (Heading & { page?: number })[];
  /** The one what's seen belongs to. */
  here?: string;
};

type Goals =
  | {
      outline: () => Outline;
      toHeading: (id: string) => void;
      /** Left out where the list has every page. */
      toPage?: (page: number) => void;
    }
  /** Slides have a list of their own, which is told how to close what it's in. Where there's room
   * it's beside them (`strip`), and shown and hidden here. */
  | {
      list: (close: () => void) => ReactNode;
      strip?: { shown: boolean; onChange: () => void };
    };

/** Under an open file: which page is seen, its headings to go to, words to find, and how large
 * it's looked at. The same for documents, slides, PDFs, text and pictures. */
export function Pill({
  page,
  pages,
  noun = "Page",
  goals,
  onFind,
  children,
}: {
  page?: number;
  /** None while it's text without pages. */
  pages?: number;
  noun?: "Page" | "Slide";
  /** Where to go to, when there's more than the one page. */
  goals?: Goals;
  onFind?: () => void;
  /** What else there is: pages or text, and the size. */
  children?: ReactNode;
}) {
  return (
    <div className="reader-pill" role="group" aria-label="View">
      {goals ? (
        <Contents
          {...{ page: page ?? 1, pages: pages ?? 0, noun }}
          {...goals}
        />
      ) : (
        !!pages && (
          <span className="reader-pill-page">
            {noun} {page} of {pages}
          </span>
        )
      )}
      {onFind && (
        <IconButton label="Find" onClick={onFind}>
          <Search />
        </IconButton>
      )}
      {children}
    </div>
  );
}

type At = { page: number; pages: number; noun: string };

/** The page that's seen, which opens what there is to go to. */
function Contents({ page, pages, noun, ...goals }: At & Goals) {
  const phone = useMediaQuery("(max-width: 639px)");
  const title = noun === "Slide" ? "Slides" : "Contents";
  const [open, setOpen] = useState<Outline | true | null>(null);
  const [wanted, setWanted] = useState(false);
  const button = useRef<HTMLButtonElement>(null);
  const beside = "strip" in goals ? goals.strip : undefined;
  const change = (yes: boolean) => {
    if (yes) setWanted(true);
    setOpen(yes ? ("outline" in goals ? goals.outline() : true) : null);
  };
  const close = () => setOpen(null);
  const press = beside
    ? { "aria-expanded": beside.shown, onClick: beside.onChange }
    : phone && {
        ...{ "aria-haspopup": "dialog" as const, "aria-expanded": !!open },
        onClick: () => change(true),
      };
  const says = beside
    ? `${beside.shown ? "Hide" : "Show"} the slides in small`
    : "Go to another place";
  const Icon = beside ? PanelLeft : List;
  const trigger = (
    <button
      ref={button}
      type="button"
      className="reader-pill-page"
      aria-label={pages ? `${noun} ${page} of ${pages}. ${says}` : "Contents"}
      {...press}
    >
      <Icon aria-hidden />
      {pages > 0 && (
        <span>
          {page} <small>/ {pages}</small>
        </span>
      )}
    </button>
  );
  if (beside) return trigger;
  const list =
    open &&
    ("list" in goals ? (
      <div className="reader-places" data-scrolls={phone || undefined}>
        {goals.list(close)}
      </div>
    ) : (
      open !== true && (
        <Places
          {...open}
          pages={pages}
          toHeading={(id) => {
            close();
            goals.toHeading(id);
          }}
          toPage={
            goals.toPage &&
            ((to) => {
              close();
              goals.toPage!(to);
            })
          }
        />
      )
    ));
  if (phone)
    return (
      <>
        {trigger}
        {wanted && (
          <Drawer open={!!open} onOpenChange={change}>
            <DrawerContent
              className="drawer-sheet"
              onCloseAutoFocus={focusBack(button)}
            >
              <SheetHead onClose={close} closeLabel="Close the contents">
                <DrawerTitle>{title}</DrawerTitle>
                <DrawerDescription className="sr-only">
                  Go to a page or a heading
                </DrawerDescription>
              </SheetHead>
              {list}
            </DrawerContent>
          </Drawer>
        )}
      </>
    );
  return (
    <Popover open={!!open} onOpenChange={change}>
      <PopoverTrigger asChild>{trigger}</PopoverTrigger>
      <PopoverContent
        aria-label={title}
        className="reader-contents"
        align="start"
        side="top"
        sideOffset={10}
        data-scrolls
      >
        {list}
      </PopoverContent>
    </Popover>
  );
}

/** A long list opens where the document is. */
const into = (button: HTMLElement | null) => {
  const list = button?.closest("[data-slot=popover-content], .reader-places");
  if (!button || !list) return;
  requestAnimationFrame(() => {
    const [own, all] = [button, list].map((one) => one.getBoundingClientRect());
    if (own!.bottom > all!.bottom - 20)
      list.scrollTop += own!.top - all!.top - all!.height / 2;
  });
};

function Places({
  headings,
  here,
  pages,
  toHeading,
  toPage,
}: Outline & {
  pages: number;
  toHeading: (id: string) => void;
  toPage?: (page: number) => void;
}) {
  const [typed, setTyped] = useState("");
  const top = Math.min(...headings.map((one) => one.level));
  return (
    <div className="reader-places">
      {pages > 1 && toPage && (
        <form
          onSubmit={(event) => {
            event.preventDefault();
            const to = parseInt(typed, 10);
            if (to >= 1) toPage(Math.min(to, pages));
          }}
        >
          <label>
            Go to page
            <input
              value={typed}
              inputMode="numeric"
              enterKeyHint="go"
              placeholder={`1–${pages}`}
              onChange={(event) =>
                setTyped(event.target.value.replace(/\D/g, ""))
              }
            />
          </label>
        </form>
      )}
      <ol>
        {headings.map((one) => (
          <li key={one.id}>
            <button
              type="button"
              ref={one.id === here ? into : undefined}
              aria-current={one.id === here ? "location" : undefined}
              style={{ "--level": one.level - top } as React.CSSProperties}
              onClick={() => toHeading(one.id)}
            >
              <span>{one.words}</span>
              {one.page !== undefined && <small>{one.page}</small>}
            </button>
          </li>
        ))}
      </ol>
    </div>
  );
}
