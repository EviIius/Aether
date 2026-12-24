import { useEffect, useRef, useState, type ReactNode } from "react";
import { List, Search } from "lucide-react";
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
  /** Slides are shown in small: what one looks like, and how wide it is for its height. */
  picture?: (id: string) => Element | null;
  shape?: number;
};

type Goals = {
  outline: () => Outline;
  toHeading: (id: string) => void;
  /** Left out where the list has every page. */
  toPage?: (page: number) => void;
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
        <Contents page={page ?? 1} pages={pages ?? 0} noun={noun} {...goals} />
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

function Contents({
  page,
  pages,
  noun,
  outline,
  toHeading,
  toPage,
}: Goals & { page: number; pages: number; noun: string }) {
  const phone = useMediaQuery("(max-width: 639px)");
  const title = noun === "Slide" ? "Slides" : "Contents";
  const [open, setOpen] = useState<Outline | null>(null);
  const [wanted, setWanted] = useState(false);
  const button = useRef<HTMLButtonElement>(null);
  const change = (yes: boolean) => {
    if (yes) setWanted(true);
    setOpen(yes ? outline() : null);
  };
  const trigger = (
    <button
      ref={button}
      type="button"
      className="reader-pill-page"
      aria-label={
        pages ? `${noun} ${page} of ${pages}. Go to another place` : "Contents"
      }
      onClick={phone ? () => change(true) : undefined}
      {...(phone && { "aria-haspopup": "dialog", "aria-expanded": !!open })}
    >
      <List aria-hidden />
      {pages > 0 && (
        <span>
          {page} <small>/ {pages}</small>
        </span>
      )}
    </button>
  );
  const list = open && (
    <Places
      {...open}
      pages={pages}
      toHeading={(id) => {
        setOpen(null);
        toHeading(id);
      }}
      toPage={
        toPage &&
        ((to) => {
          setOpen(null);
          toPage(to);
        })
      }
    />
  );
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
              <SheetHead
                onClose={() => setOpen(null)}
                closeLabel="Close the contents"
              >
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

/** A slide in small, drawn once it's near the view. */
function Thumb({
  id,
  picture,
  shape,
}: Required<Pick<Outline, "picture" | "shape">> & { id: string }) {
  const box = useRef<HTMLSpanElement>(null);
  useEffect(() => {
    const element = box.current;
    if (!element) return;
    const observer = new IntersectionObserver(
      ([entry]) => {
        const own = entry!.isIntersecting && picture(id)?.cloneNode(true);
        if (!(own instanceof HTMLElement)) return;
        observer.disconnect();
        own.style.zoom = String(
          element.clientWidth / parseFloat(own.style.width),
        );
        element.replaceChildren(own);
      },
      { rootMargin: "300px" },
    );
    observer.observe(element);
    return () => observer.disconnect();
  }, [id, picture]);
  return (
    <span
      ref={box}
      className="reader-thumb"
      style={{ aspectRatio: shape }}
      inert
      aria-hidden
    />
  );
}

function Places({
  headings,
  here,
  picture,
  shape = 1,
  pages,
  toHeading,
  toPage,
}: Outline & Omit<Goals, "outline"> & { pages: number }) {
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
      {picture ? (
        <ol className="reader-thumbs">
          {headings.map((one) => (
            <li key={one.id}>
              <button
                type="button"
                className="reader-slide"
                ref={one.id === here ? into : undefined}
                aria-current={one.id === here ? "location" : undefined}
                onClick={() => toHeading(one.id)}
              >
                <Thumb id={one.id} picture={picture} shape={shape} />
                <span className="reader-slide-name">
                  <small>{one.page}</small>
                  <span>{one.words}</span>
                </span>
              </button>
            </li>
          ))}
        </ol>
      ) : (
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
      )}
    </div>
  );
}
