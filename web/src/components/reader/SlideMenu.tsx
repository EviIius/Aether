import { useState } from "react";
import {
  ArrowDown,
  ArrowUp,
  Copy,
  GalleryVertical,
  Image,
  Link2,
  Shapes as ShapesIcon,
  Table,
  Trash2,
  Type,
} from "lucide-react";
import type { SlideLayout } from "@/lib/files";
import { FORMS, type Form } from "./shapes";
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
  onShape: (form: Form) => void;
  layouts: SlideLayout[];
  /** How a slide looks that begins with a layout, and how wide slides are for their height. */
  drawn: (layout: string) => Promise<Element | null>;
  shape: number;
};

type New = "text" | "picture" | "link";
/** What there's more to choose from of. */
type More = "shape" | "table";
const PUTS: Entry<New>[] = [
  ["text", "Text box", Type],
  ["picture", "Picture", Image],
  ["link", "Link", Link2],
];
/** The same in a panel, where some of it is under a tile. */
const TILES: Entry<New | More>[] = [
  ...PUTS.slice(0, 2),
  ["shape", "Shape", ShapesIcon],
  ["table", "Table", Table],
];
const DONE: Entry<What | "new">[] = [
  ["new", "New slide", GalleryVertical],
  ["copy", "Duplicate", Copy],
  ["up", "Move up", ArrowUp],
  ["down", "Move down", ArrowDown],
];
const GONE: Entry<What> = ["delete", "Delete slide", Trash2];

/** Puts something new on a slide. A link is made of words that are selected (`linking`). Where
 * there's more under these (`folded`), a shape or a table's size is only asked for once one is
 * wanted. */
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
  const [open, setOpen] = useState<More | null>(null);
  const put = { text: at.onText, picture: at.onPicture, link: onLink };
  const choose = (what: New | More) => {
    if (what === "shape" || what === "table")
      return setOpen(open === what ? null : what);
    onDone();
    put[what]();
  };
  return (
    <>
      {folded ? (
        <Things
          label="Insert"
          all={linking ? [...TILES, PUTS[2]!] : TILES}
          folds={{ shape: open === "shape", table: open === "table" }}
          onChoose={choose}
        />
      ) : (
        <Things
          label="Insert"
          all={PUTS}
          off={linking ? [] : ["link"]}
          onChoose={choose}
        />
      )}
      {(!folded || open === "shape") && (
        <NewShape
          onChoose={(form) => {
            onDone();
            at.onShape(form);
          }}
        />
      )}
      {(!folded || open === "table") && (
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

/** The shapes there are, in small. */
function NewShape({ onChoose }: { onChoose: (form: Form) => void }) {
  return (
    <div className="word-new" role="group" aria-label="New shape">
      <h3>Shape</h3>
      <div className="shape-pad">
        {FORMS.map((form) => (
          <button
            key={form.form}
            type="button"
            aria-label={form.name}
            title={form.name}
            onClick={() => onChoose(form)}
          >
            <svg viewBox="0 0 20 16" aria-hidden>
              <path d={form.icon} />
            </svg>
          </button>
        ))}
      </div>
    </div>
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
