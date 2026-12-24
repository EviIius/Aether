import { useRef, useState } from "react";
import { List } from "lucide-react";
import { SheetHead } from "@/components/app/SheetHead";
import { Choices } from "@/components/settings/rows";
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
import { Zoom } from "./zoom";

export type Heading = { id: string; level: number; words: string };

/** What there is to go to in a document, asked for when it's opened. */
export type Outline = {
  /** Each heading, with its page where there are pages. */
  headings: (Heading & { page?: number })[];
  /** The one what's seen belongs to. */
  here?: string;
};

type Goals = {
  outline: () => Outline;
  toHeading: (id: string) => void;
  toPage: (page: number) => void;
};

/** Under a document: which page is seen, its headings to go to, and how large it's looked at. On a
 * phone, whether that's pages or text. */
export function WordPill({
  page,
  pages,
  several,
  paged,
  setPaged,
  zoom,
  ...goals
}: Goals & {
  page: number;
  /** None while it's text without pages. */
  pages: number;
  /** It has headings. */
  several: boolean;
  /** Whether it's pages, where both can be had. */
  paged?: boolean;
  setPaged: (paged: boolean) => void;
  zoom: React.ComponentProps<typeof Zoom>;
}) {
  return (
    <div className="word-pill" role="group" aria-label="View">
      {(several || pages > 1) && (
        <Contents page={page} pages={pages} {...goals} />
      )}
      {pages === 1 && !several && (
        <span className="word-pill-page">Page 1 of 1</span>
      )}
      {paged !== undefined && (
        <Choices
          value={paged ? "pages" : "text"}
          options={[
            { value: "text", label: "Text" },
            { value: "pages", label: "Pages" },
          ]}
          onChange={(value) => setPaged(value === "pages")}
        />
      )}
      <Zoom {...zoom} />
    </div>
  );
}

function Contents({
  page,
  pages,
  outline,
  toHeading,
  toPage,
}: Goals & { page: number; pages: number }) {
  const phone = useMediaQuery("(max-width: 639px)");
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
      className="word-pill-page"
      aria-label={
        pages ? `Page ${page} of ${pages}. Go to another place` : "Contents"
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
      toPage={(to) => {
        setOpen(null);
        toPage(to);
      }}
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
                <DrawerTitle>Contents</DrawerTitle>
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
        aria-label="Contents"
        className="word-contents"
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
  const list = button?.closest("[data-slot=popover-content], .word-places");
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
}: Outline & Omit<Goals, "outline"> & { pages: number }) {
  const [typed, setTyped] = useState("");
  const top = Math.min(...headings.map((one) => one.level));
  return (
    <div className="word-places">
      {pages > 1 && (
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
      {headings.length > 0 && (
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
