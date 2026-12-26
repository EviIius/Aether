import { useState } from "react";
import {
  ArrowDown,
  ArrowUp,
  Copy,
  GalleryVertical,
  Image,
  Link2,
  Table,
  Trash2,
  Type,
} from "lucide-react";
import type { SlideLayout } from "@/lib/files";
import { Thumb } from "./Thumb";
import type { What } from "./useSlides";
import { NewTable, Things, type Entry } from "./WordInsert";

/** What there is to put on a slide, what's done to a whole one, and what a new one can begin with.
 * In menus over the deck on a computer, and in a phone's panel. */

/** The slide that's worked on: which one, of how many. */
export type AtSlide = {
  slide: number;
  count: number;
  onSlide: (what: What) => void;
  /** A new one after it, with this layout, or the usual one. */
  onNew: (layout?: string) => void;
  /** Puts something on it. */
  onText: () => void;
  onPicture: () => void;
  /** So many rows and columns. */
  onTable: (size: [number, number]) => void;
  layouts: SlideLayout[];
  /** How a slide looks that begins with a layout, and how wide slides are for their height. */
  drawn: (layout: string) => Promise<Element | null>;
  shape: number;
};

type New = "text" | "picture" | "table" | "link";
const PUTS: Entry<New>[] = [
  ["text", "Text box", Type],
  ["picture", "Picture", Image],
  ["table", "Table", Table],
  ["link", "Link", Link2],
];
const DONE: Entry<What | "new">[] = [
  ["new", "New slide", GalleryVertical],
  ["copy", "Duplicate", Copy],
  ["up", "Move up", ArrowUp],
  ["down", "Move down", ArrowDown],
];
const GONE: Entry<What> = ["delete", "Delete slide", Trash2];

/** Puts something new on a slide. A link is made of words that are selected (`linking`). Where
 * there's more under these (`folded`), a table's size is only asked for once one is wanted. */
export function Puts({
  at,
  linking,
  folded,
  onLink,
  onDone,
}: {
  at: AtSlide;
  linking: boolean;
  folded?: boolean;
  onLink: () => void;
  onDone: () => void;
}) {
  const [sizing, setSizing] = useState(false);
  const put = { text: at.onText, picture: at.onPicture, link: onLink };
  return (
    <>
      <Things
        label="Insert"
        all={folded ? PUTS : PUTS.filter(([name]) => name !== "table")}
        off={linking ? [] : ["link"]}
        folds={{ name: "table", open: sizing }}
        onChoose={(what) => {
          if (what === "table") return setSizing(!sizing);
          onDone();
          put[what]();
        }}
      />
      {(sizing || !folded) && (
        <NewTable
          onChoose={(size) => {
            onDone();
            at.onTable(size);
          }}
        />
      )}
    </>
  );
}

export function SlideActs({ at, onDone }: { at: AtSlide; onDone: () => void }) {
  const { slide, count, onSlide, onNew, layouts } = at;
  const off: What[] = [
    ...(slide === 0 ? (["up"] as const) : []),
    ...(slide >= count - 1 ? (["down"] as const) : []),
    ...(count <= 1 ? (["delete"] as const) : []),
  ];
  const some = !!count;
  return (
    <>
      <Things
        label="Slide"
        all={some ? [...DONE, GONE] : DONE.slice(0, 1)}
        off={off}
        lasting
        onChoose={(what) => {
          onDone();
          if (what === "new") onNew();
          else onSlide(what);
        }}
      />
      {layouts.length > 1 && (
        <Layouts
          {...at}
          onChoose={(layout) => {
            onDone();
            onNew(layout);
          }}
        />
      )}
    </>
  );
}

/** The layouts there are, each as a slide begins with it. Those of another design are apart. */
function Layouts({
  layouts,
  drawn,
  shape,
  onChoose,
}: Pick<AtSlide, "layouts" | "drawn" | "shape"> & {
  onChoose: (layout: string) => void;
}) {
  return (
    <section className="slide-layouts" aria-label="New slide with a layout">
      <h3 aria-hidden>New slide with</h3>
      <ul>
        {layouts.map(({ id, name, master }, at) => (
          <li
            key={id}
            data-apart={
              (at > 0 && layouts[at - 1]!.master !== master) || undefined
            }
          >
            <button type="button" onClick={() => onChoose(id)}>
              <Thumb picture={() => drawn(id)} shape={shape} />
              <span>{name}</span>
            </button>
          </li>
        ))}
      </ul>
    </section>
  );
}
