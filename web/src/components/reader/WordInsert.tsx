import { useState } from "react";
import {
  BetweenHorizontalEnd,
  BetweenHorizontalStart,
  BetweenVerticalEnd,
  BetweenVerticalStart,
  Columns3,
  Grid2x2X,
  Image,
  Link2,
  Minus,
  Rows3,
  SeparatorHorizontal,
  type LucideIcon,
} from "lucide-react";
import type { Cells } from "./cells";
import { noClick } from "./quiet";
import type { WordActs } from "./word-acts";

/** What can be put into a document, and what's done to the rows and columns of a table: in menus
 * over it on a computer, and in a phone's panel where the keyboard was. */

export type Entry<Name> = readonly [Name, string, LucideIcon];

const ADDS: Entry<Cells>[] = [
  ["above", "Row above", BetweenHorizontalEnd],
  ["below", "Row below", BetweenHorizontalStart],
  ["left", "Column left", BetweenVerticalEnd],
  ["right", "Column right", BetweenVerticalStart],
];

const many = (count: number, one: string) =>
  count > 1 ? `${count} ${one}s` : one;

/** What there is to do in a table. `cells` is how many rows and columns are selected. */
export function CellTools({
  cells: [rows, columns],
  onChoose,
}: {
  cells: [number, number];
  onChoose: (what: Cells) => void;
}) {
  const drops: Entry<Cells>[] = [
    ["rows", `Delete ${many(rows, "row")}`, Rows3],
    ["columns", `Delete ${many(columns, "column")}`, Columns3],
    ["table", "Delete table", Grid2x2X],
  ];
  return (
    <>
      <Things label="Add" all={ADDS} onChoose={onChoose} />
      <Things label="Delete" all={drops} onChoose={onChoose} lasting />
    </>
  );
}

const NEW: Entry<"link" | "picture" | "page" | "rule">[] = [
  ["link", "Link", Link2],
  ["picture", "Picture", Image],
  ["page", "Page break", SeparatorHorizontal],
  ["rule", "Line", Minus],
];

/** What stands among the words, in a cell of a table too. */
const AMONG = NEW.slice(0, 2);

/** What there is to put in. `onChoose` is told how; a link is written first, and a picture
 * chosen. */
export function NewThings({
  onChoose,
  onLink,
  onPicture,
  within,
}: {
  onChoose: (put: (acts: WordActs) => void) => void;
  onLink: () => void;
  onPicture: () => void;
  /** The caret is in a cell. */
  within?: boolean;
}) {
  return (
    <>
      <Things
        label="Insert"
        all={within ? AMONG : NEW}
        onChoose={(what) =>
          what === "link"
            ? onLink()
            : what === "picture"
              ? onPicture()
              : onChoose((acts) => acts[what]())
        }
      />
      {!within && (
        <NewTable onChoose={(size) => onChoose((acts) => acts.table(size))} />
      )}
    </>
  );
}

/** Some things to choose from: below each other in a menu, beside each other in the panel. */
export function Things<Name extends string>({
  label,
  all,
  onChoose,
  lasting,
  off = [],
  folds,
}: {
  label: string;
  all: Entry<Name>[];
  onChoose: (name: Name) => void;
  /** They take something away. */
  lasting?: boolean;
  /** Those that can't be chosen now. */
  off?: Name[];
  /** One that shows more to choose from under them, and whether it does. */
  folds?: { name: Name; open: boolean };
}) {
  return (
    <ul
      className="word-things"
      aria-label={label}
      data-lasting={lasting || undefined}
    >
      {all.map(([name, title, Icon]) => (
        <li key={name}>
          <button
            type="button"
            disabled={off.includes(name)}
            aria-expanded={folds?.name === name ? folds.open : undefined}
            onClick={() => onChoose(name)}
          >
            <Icon aria-hidden />
            <span>{title}</span>
          </button>
        </li>
      ))}
    </ul>
  );
}

const DOWN = 5;
const ACROSS = 8;
const said = ([down, across]: [number, number]) =>
  `${across} ${across > 1 ? "columns" : "column"}, ${down} ${down > 1 ? "rows" : "row"}`;

/** A pad to choose how large a new table is: over it with a mouse or a finger, or with the arrow
 * keys. */
export function NewTable({
  onChoose,
}: {
  onChoose: (size: [number, number]) => void;
}) {
  const [size, setSize] = useState<[number, number] | null>(null);
  const [down, across] = size ?? [1, 1];
  const at = (event: React.PointerEvent): [number, number] | null => {
    // A finger that's moved on is still told of where it began.
    const under = document.elementFromPoint(event.clientX, event.clientY);
    const cell = under?.closest<HTMLElement>("[data-size]")?.dataset.size;
    return cell ? (cell.split(" ").map(Number) as [number, number]) : null;
  };
  const walk = (event: React.KeyboardEvent) => {
    const step = {
      ArrowUp: [-1, 0],
      ArrowDown: [1, 0],
      ArrowLeft: [0, -1],
      ArrowRight: [0, 1],
    }[event.key];
    if (!step) return;
    event.preventDefault();
    event.stopPropagation();
    const next: [number, number] = [
      Math.min(DOWN, Math.max(1, down + step[0]!)),
      Math.min(ACROSS, Math.max(1, across + step[1]!)),
    ];
    setSize(next);
    event.currentTarget
      .querySelector<HTMLElement>(`[data-size="${next.join(" ")}"]`)
      ?.focus();
  };
  return (
    <div className="word-new" role="group" aria-label="New table">
      <h3>
        Table <output>{size ? said(size) : "Choose its size"}</output>
      </h3>
      <div
        className="word-pad"
        onPointerDown={(event) => setSize(at(event))}
        onPointerMove={(event) => setSize(at(event))}
        onPointerLeave={() => setSize(null)}
        onPointerUp={(event) => {
          const chosen = at(event);
          if (!chosen) return;
          // What's under it once it's gone isn't meant.
          noClick();
          onChoose(chosen);
        }}
        onKeyDown={walk}
      >
        {Array.from({ length: DOWN * ACROSS }, (_, index) => {
          const own: [number, number] = [
            Math.floor(index / ACROSS) + 1,
            (index % ACROSS) + 1,
          ];
          const [row, column] = own;
          return (
            <button
              key={index}
              type="button"
              data-size={own.join(" ")}
              aria-label={said(own)}
              tabIndex={row === down && column === across ? 0 : -1}
              data-on={(size && row <= down && column <= across) || undefined}
              onFocus={() => setSize(own)}
              // Pressed with a key: a mouse or a finger has been seen to.
              onClick={(event) => !event.detail && onChoose(own)}
            />
          );
        })}
      </div>
    </div>
  );
}
