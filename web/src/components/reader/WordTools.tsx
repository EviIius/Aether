import { useEffect, useRef, useState, type ReactNode } from "react";
import {
  Baseline,
  Bold,
  Check,
  ChevronDown,
  ChevronLeft,
  Highlighter,
  IndentDecrease,
  IndentIncrease,
  Italic,
  List,
  ListOrdered,
  Minus,
  Plus,
  Redo2,
  RemoveFormatting,
  Strikethrough,
  Table,
  TextAlignCenter,
  TextAlignEnd,
  TextAlignJustify,
  TextAlignStart,
  Underline,
  Undo2,
  UnfoldVertical,
  X,
} from "lucide-react";
import { IconButton } from "@/components/app/IconButton";
import {
  Popover,
  PopoverContent,
  PopoverTrigger,
} from "@/components/ui/popover";
import type { Inked, WordStyle } from "@/lib/files";
import { segments } from "@/lib/segments";
import { fontStack, type fontsFor } from "./fonts";
import { sizeAfter, type Mark, type Shown } from "./format";
import type { Cells } from "./grid";
import type { Kind } from "./looks";
import type { Size } from "./photos";
import type { Picture } from "./pictures";
import type { Panel } from "./tools";
import { CellTools, NewThings } from "./WordInsert";

/** The tools over a document. On a computer they're in a row, with what's needed less often in two
 * menus: how letters look, and how paragraphs stand. On a phone those are in a panel that takes
 * the place of the keyboard, so that the words stay in view while they change. */

const MARKS = {
  bold: ["Bold", Bold],
  italic: ["Italic", Italic],
  underline: ["Underline", Underline],
  strikeThrough: ["Strikethrough", Strikethrough],
} as const;

/** What there is to do to what's selected. */
export type Acts = {
  mark: (mark: Mark) => void;
  ink: (change: Inked) => void;
  plain: () => void;
  style: (id: string) => void;
  list: (kind: Kind) => void;
  align: (side: string) => void;
  indent: (step: 1 | -1) => void;
  line: (line: number) => void;
  /** To the rows and columns that are selected in a table. */
  cells: (what: Cells) => void;
  /** A new table, so many rows high and so many columns wide. */
  table: (size: [number, number]) => void;
  /** The end of a page, and a line across it. */
  page: () => void;
  rule: () => void;
  /** A link of what's selected or that the caret is in, or else of these words. */
  link: (address: string, words?: string) => void;
  unlink: () => void;
  /** A picture that has been taken in, and how large it is by itself; and to the one that's
   * selected. */
  picture: (name: string, size: Size) => void;
  pictured: (more: { box?: Size; alt?: string }) => void;
  /** Takes out what's selected. */
  takeOut: () => void;
};
export type Now = Shown & {
  /** How many rows and columns are selected, in a table. */
  cells?: [number, number];
  /** The picture that's selected by itself. */
  picture?: Picture | null;
};
type Props = {
  /** How what's selected looks. Nothing while the caret isn't in the text. */
  now: Now | null;
  styles: WordStyle[];
  fonts: ReturnType<typeof fontsFor>;
  acts: Acts;
};
/** Has a link be written, or a picture be chosen. */
type Asks = { onLink: () => void; onPicture: () => void };

const SIDES = [
  ["left", "Align left", TextAlignStart],
  ["center", "Center", TextAlignCenter],
  ["right", "Align right", TextAlignEnd],
  ["justify", "Justify", TextAlignJustify],
] as const;
const APART = [1, 1.15, 1.5, 2];
const LISTS = [
  ["bullet", "Bulleted list", List],
  ["number", "Numbered list", ListOrdered],
] as const;

type Swatch = [colour: string, name: string];
/** Dark enough to be read on paper. */
const COLORS: Swatch[] = [
  ["", "Automatic"],
  ["#595959", "Gray"],
  ["#C00000", "Red"],
  ["#B45309", "Orange"],
  ["#2E7D32", "Green"],
  ["#00707A", "Teal"],
  ["#1F5FBF", "Blue"],
  ["#7030A0", "Purple"],
];
/** Light enough to be read on. */
const HIGHLIGHTS: Swatch[] = [
  ["", "None"],
  ["#FFF2A8", "Yellow"],
  ["#D3F1C8", "Green"],
  ["#CDE4FF", "Blue"],
  ["#FBD5E2", "Pink"],
  ["#E6DAF8", "Purple"],
  ["#FFDFBF", "Orange"],
  ["#E3E3E0", "Gray"],
];

/** The styles everybody knows. The others are the document's own. */
const USUAL = /^(normal|title|subtitle|heading \d|quote)$/i;
const nameOf = ({ name, listed }: WordStyle) =>
  listed
    ? "List"
    : name.toLowerCase() === "normal"
      ? "Normal text"
      : name.slice(0, 1).toUpperCase() + name.slice(1);

/** A style's name as its letters look. */
function Sample({ style }: { style: WordStyle }) {
  const { size = 11, font, b, i } = style.look.look;
  return (
    <span
      style={{
        fontFamily: fontStack(font) || undefined,
        fontSize: `${Math.min(22, 9.5 + size * 0.42)}px`,
        fontWeight: b ? 700 : 400,
        fontStyle: i ? "italic" : undefined,
      }}
    >
      {nameOf(style)}
    </span>
  );
}

function Styles({ now, styles, acts }: Omit<Props, "fonts">) {
  const offered = styles.filter(({ listed, hidden }) => !listed && !hidden);
  const own = offered.findIndex(({ name }) => !USUAL.test(name));
  return (
    <ul className="word-styles">
      {offered.map((style, at) => (
        <li key={style.id} data-own={at === own || undefined}>
          <button
            type="button"
            aria-pressed={now?.style === style.id}
            onClick={() => acts.style(style.id)}
          >
            <Sample style={style} />
            <Check aria-hidden />
          </button>
        </li>
      ))}
    </ul>
  );
}

/** Some choices and what they're about: in words, or with a sign where there's less room. */
function About({
  label,
  Icon,
  children,
}: {
  label: string;
  Icon: typeof List;
  children: ReactNode;
}) {
  return (
    <div className="word-about" role="group" aria-label={label}>
      <h3 aria-hidden>{label}</h3>
      <Icon aria-hidden />
      {children}
    </div>
  );
}

function Swatches({
  all,
  chosen,
  onChoose,
}: {
  all: Swatch[];
  chosen?: string;
  onChoose: (colour: string | null) => void;
}) {
  return (
    <div className="word-swatches">
      {all.map(([colour, name]) => (
        <button
          key={name}
          type="button"
          aria-label={name}
          title={name}
          aria-pressed={chosen?.toUpperCase() === colour.toUpperCase()}
          onClick={() => onChoose(colour || null)}
        >
          <span
            data-none={!colour || undefined}
            style={colour ? { background: colour } : undefined}
          />
        </button>
      ))}
    </div>
  );
}

/** The fonts to choose from, each in its own letters: the document's, and then the others. */
function Fonts({
  now,
  acts,
  fonts,
  onDone,
}: Omit<Props, "styles"> & { onDone: () => void }) {
  const list = useRef<HTMLUListElement>(null);
  useEffect(() => {
    const own = list.current?.querySelector<HTMLElement>("[aria-pressed=true]");
    own?.scrollIntoView({ block: "nearest" });
    // Opened with the keys, the way goes on from the one there is. The button it was opened with
    // has gone.
    if (document.activeElement === document.body)
      (own ?? list.current?.querySelector("button"))?.focus();
  }, []);
  return (
    <ul ref={list} className="word-styles word-fonts" aria-label="Fonts">
      {fonts.all.map((name, at) => (
        <li key={name} data-own={(at && at === fonts.own) || undefined}>
          <button
            type="button"
            aria-pressed={now?.font === name}
            onClick={() => {
              acts.ink({ font: name });
              onDone();
            }}
          >
            <span style={{ fontFamily: fontStack(name) }}>{name}</span>
            <Check aria-hidden />
          </button>
        </li>
      ))}
    </ul>
  );
}

function Back({ onDone }: { onDone: () => void }) {
  return (
    <button type="button" className="word-back" onClick={onDone}>
      <ChevronLeft aria-hidden />
      Font
    </button>
  );
}

/** How letters look, in a menu: a list of fonts takes the place of the rest. */
function LettersMenu(props: Omit<Props, "styles">) {
  const [choosing, setChoosing] = useState(false);
  const onDone = () => setChoosing(false);
  return choosing ? (
    <>
      <Back onDone={onDone} />
      <Fonts {...props} onDone={onDone} />
    </>
  ) : (
    <Letters {...props} onFonts={() => setChoosing(true)} />
  );
}

/** Font, size, colour, what's behind them, and back to how the paragraph has them. */
function Letters({
  now,
  acts,
  onFonts,
}: Omit<Props, "styles" | "fonts"> & { onFonts: () => void }) {
  const { size, font, color, hl, marks = [] } = now ?? {};
  const [struck, Strike] = MARKS.strikeThrough;
  return (
    <>
      <button
        type="button"
        className="word-font"
        aria-label={font ? `Font: ${font}` : "Font"}
        onClick={onFonts}
      >
        <span style={{ fontFamily: fontStack(font) || undefined }}>
          {font ?? "Several fonts"}
        </span>
        <ChevronDown aria-hidden />
      </button>
      <div className="word-row">
        <span className="word-size" role="group" aria-label="Size">
          {([-1, 1] as const).map((step) => (
            <button
              key={step}
              type="button"
              aria-label={step < 0 ? "Smaller letters" : "Larger letters"}
              disabled={!size || sizeAfter(size, step) === size}
              onClick={() => size && acts.ink({ size: sizeAfter(size, step) })}
            >
              {step < 0 ? <Minus aria-hidden /> : <Plus aria-hidden />}
            </button>
          ))}
          <output aria-live="polite">{size ? +size.toFixed(1) : "–"}</output>
        </span>
        <IconButton
          label={struck}
          aria-pressed={marks.includes("strikeThrough")}
          onClick={() => acts.mark("strikeThrough")}
        >
          <Strike />
        </IconButton>
        <IconButton label="Clear formatting" onClick={acts.plain}>
          <RemoveFormatting />
        </IconButton>
      </div>
      <About label="Color" Icon={Baseline}>
        <Swatches
          all={COLORS}
          chosen={now ? color : undefined}
          onChoose={(color) => acts.ink({ color })}
        />
      </About>
      <About label="Highlight" Icon={Highlighter}>
        <Swatches
          all={HIGHLIGHTS}
          chosen={now ? hl : undefined}
          onChoose={(hl) => acts.ink({ hl })}
        />
      </About>
    </>
  );
}

/** The side paragraphs stand at, how far in, and how far apart their lines are; and in the panel,
 * where the row may be too short for them, the lists. */
function Lines({
  now,
  acts,
  lists,
}: Omit<Props, "styles" | "fonts"> & { lists?: boolean }) {
  const indent = (
    <span className="word-choices" role="group" aria-label="Indent">
      <button
        type="button"
        aria-label="Less indent"
        title="Less indent"
        onClick={() => acts.indent(-1)}
      >
        <IndentDecrease aria-hidden />
      </button>
      <button
        type="button"
        aria-label="More indent"
        title="More indent"
        onClick={() => acts.indent(1)}
      >
        <IndentIncrease aria-hidden />
      </button>
    </span>
  );
  return (
    <>
      <div className="word-row">
        <span
          className="word-choices"
          role="group"
          aria-label="Alignment"
          data-segments
          ref={segments}
        >
          {SIDES.map(([side, label, Icon]) => (
            <button
              key={side}
              type="button"
              aria-label={label}
              title={label}
              aria-pressed={now?.align === side}
              onClick={() => acts.align(side)}
            >
              <Icon aria-hidden />
            </button>
          ))}
        </span>
        {lists ? (
          <span
            className="word-choices"
            role="group"
            aria-label="List"
            data-segments
            ref={segments}
          >
            {LISTS.map(([kind, label, Icon]) => (
              <button
                key={kind}
                type="button"
                aria-label={label}
                aria-pressed={now?.list === kind}
                onClick={() => acts.list(kind)}
              >
                <Icon aria-hidden />
              </button>
            ))}
          </span>
        ) : (
          indent
        )}
      </div>
      <div className="word-row">
        <About label="Line spacing" Icon={UnfoldVertical}>
          <span className="word-choices" data-segments ref={segments}>
            {APART.map((line) => (
              <button
                key={line}
                type="button"
                aria-pressed={Math.abs((now?.line ?? 0) - line) < 0.01}
                onClick={() => acts.line(line)}
              >
                {line}
              </button>
            ))}
          </span>
        </About>
        {lists && indent}
      </div>
    </>
  );
}

/** A menu under a button in the row. It leaves the caret in the text, unless it's opened with the
 * keyboard: then the arrows go through it. */
function Menu({
  label,
  className,
  trigger,
  disabled,
  kind,
  children,
}: {
  label: string;
  className?: string;
  trigger: ReactNode;
  disabled: boolean;
  kind?: "list" | "things" | "new";
  children: (close: () => void) => ReactNode;
}) {
  const [open, setOpen] = useState(false);
  const pressed = useRef(false);
  return (
    <Popover open={open} onOpenChange={setOpen}>
      <PopoverTrigger asChild>
        <button
          type="button"
          className={className}
          aria-label={label}
          disabled={disabled}
          onPointerDown={() => (pressed.current = true)}
          onKeyDown={() => (pressed.current = false)}
        >
          {trigger}
          <ChevronDown aria-hidden />
        </button>
      </PopoverTrigger>
      <PopoverContent
        aria-label={label}
        className={kind ? `word-menu word-menu-${kind}` : "word-menu"}
        align="start"
        sideOffset={6}
        onOpenAutoFocus={(event) => pressed.current && event.preventDefault()}
        onCloseAutoFocus={(event) => pressed.current && event.preventDefault()}
        onKeyDown={walk}
      >
        {children(() => setOpen(false))}
      </PopoverContent>
    </Popover>
  );
}

/** Up and down go from button to button. */
function walk(event: React.KeyboardEvent<HTMLElement>) {
  const step = { ArrowDown: 1, ArrowUp: -1 }[event.key];
  if (!step) return;
  const all = [...event.currentTarget.querySelectorAll("button")].filter(
    (one) => !one.disabled,
  );
  const at = all.indexOf(document.activeElement as HTMLButtonElement);
  if (at < 0) return;
  event.preventDefault();
  all[(at + step + all.length) % all.length]!.focus();
}

/** The tools in their row. */
export function WordTools({
  now,
  styles,
  fonts,
  acts,
  phone,
  panel,
  onPanel,
  can,
  turn,
  onLink,
  onPicture,
  children,
}: Props &
  Asks & {
    phone: boolean;
    /** What the phone's panel shows, if it's there. */
    panel: Panel | null;
    onPanel: (which: Panel) => void;
    can: { undo: boolean; redo: boolean };
    turn: (way: "undo" | "redo") => void;
    /** What else there is for this document: its comments, and its changes. */
    children?: ReactNode;
  }) {
  const idle = !now;
  const style = styles.find(({ id }) => id === now?.style);
  const Side = SIDES.find(([side]) => side === now?.align)?.[2];
  const lists = LISTS.map(([kind, label, Icon]) => (
    <IconButton
      key={kind}
      label={label}
      disabled={idle}
      aria-pressed={now?.list === kind}
      onClick={() => acts.list(kind)}
    >
      <Icon />
    </IconButton>
  ));
  const marks = (["bold", "italic", "underline"] as const).map((mark) => {
    const [label, Icon] = MARKS[mark];
    return (
      <IconButton
        key={mark}
        label={label}
        disabled={idle}
        aria-pressed={!!now?.marks?.includes(mark)}
        onClick={() => acts.mark(mark)}
      >
        <Icon />
      </IconButton>
    );
  });
  return (
    <div
      className="reader-tools word-tools"
      role="toolbar"
      aria-label="Formatting"
      // Whatever is pressed here, what's selected in the text stays.
      onMouseDown={(event) => event.preventDefault()}
    >
      {phone ? (
        <>
          <button
            type="button"
            className="word-format"
            aria-label="Format"
            aria-expanded={panel === "format"}
            onClick={() => onPanel("format")}
          >
            Aa
          </button>
          <button
            type="button"
            className="word-format"
            aria-label="Insert"
            aria-expanded={panel === "insert"}
            onClick={() => onPanel("insert")}
          >
            <Plus aria-hidden />
          </button>
          <Row idle={idle}>
            {marks}
            {lists}
          </Row>
        </>
      ) : (
        <Row idle={idle}>
          <Menu
            label={`Style: ${style ? nameOf(style) : "several"}`}
            className="word-style"
            disabled={idle}
            kind="list"
            trigger={
              <span>{style ? nameOf(style) : now ? "Several" : "Style"}</span>
            }
          >
            {(close) => (
              <Styles
                {...{ now, styles }}
                acts={{
                  ...acts,
                  style: (id) => {
                    close();
                    acts.style(id);
                  },
                }}
              />
            )}
          </Menu>
          <span className="reader-tools-rule" aria-hidden />
          {marks}
          <Menu
            label="Letters"
            className="word-more"
            disabled={idle}
            trigger={
              <Baseline
                aria-hidden
                className="word-tone"
                style={
                  now?.tone
                    ? ({ "--tone": now.tone } as React.CSSProperties)
                    : undefined
                }
              />
            }
          >
            {() => <LettersMenu {...{ now, acts, fonts }} />}
          </Menu>
          <span className="reader-tools-rule" aria-hidden />
          {lists}
          <Menu
            label="Paragraph"
            className="word-more"
            disabled={idle}
            trigger={
              Side ? <Side aria-hidden /> : <TextAlignStart aria-hidden />
            }
          >
            {() => <Lines {...{ now, acts }} />}
          </Menu>
          <span className="reader-tools-rule" aria-hidden />
          <Menu
            label="Insert"
            className="word-more"
            disabled={idle}
            kind="new"
            trigger={<Plus aria-hidden />}
          >
            {(close) => (
              <NewThings
                within={!!now?.cells}
                onLink={() => {
                  close();
                  onLink();
                }}
                onPicture={() => {
                  close();
                  onPicture();
                }}
                onChoose={(put) => {
                  close();
                  put(acts);
                }}
              />
            )}
          </Menu>
          {now?.cells && (
            <Menu
              label="Table"
              className="word-more"
              disabled={idle}
              kind="things"
              trigger={<Table aria-hidden />}
            >
              {(close) => (
                <CellTools
                  cells={now.cells!}
                  onChoose={(what) => {
                    close();
                    acts.cells(what);
                  }}
                />
              )}
            </Menu>
          )}
        </Row>
      )}
      <span className="reader-tools-gap" />
      {children}
      <IconButton
        label="Undo"
        disabled={!can.undo}
        onClick={() => turn("undo")}
      >
        <Undo2 />
      </IconButton>
      <IconButton
        label="Redo"
        disabled={!can.redo}
        onClick={() => turn("redo")}
      >
        <Redo2 />
      </IconButton>
    </div>
  );
}

/** Tools that may be more than fit: they scroll, and fade out where there are more. While none of
 * them can be used, the row itself is what a keyboard scrolls. */
function Row({ idle, children }: { idle: boolean; children: ReactNode }) {
  const row = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const element = row.current;
    if (!element) return;
    const look = () => {
      const { scrollLeft, scrollWidth, clientWidth } = element;
      element.toggleAttribute("data-before", scrollLeft > 2);
      element.toggleAttribute(
        "data-after",
        scrollLeft + clientWidth < scrollWidth - 2,
      );
    };
    look();
    const observer = new ResizeObserver(look);
    observer.observe(element);
    element.addEventListener("scroll", look, { passive: true });
    return () => {
      observer.disconnect();
      element.removeEventListener("scroll", look);
    };
  }, []);
  return (
    <div
      ref={row}
      className="word-tools-row"
      role="group"
      aria-label="Tools"
      tabIndex={idle ? 0 : undefined}
    >
      {children}
    </div>
  );
}

/** On a phone: everything there is to set, or to put in, where the keyboard was. */
export function WordPanel({
  which,
  now,
  styles,
  fonts,
  acts,
  onLink,
  onPicture,
  onClose,
}: Props & Asks & { which: Panel; onClose: () => void }) {
  const format = which === "format";
  const [choosing, setChoosing] = useState(false);
  return (
    <section
      className="word-panel"
      aria-label={format ? "Format" : "Insert"}
      onMouseDown={(event) => event.preventDefault()}
    >
      <header>
        {choosing && format ? (
          <Back onDone={() => setChoosing(false)} />
        ) : format ? (
          <Styles {...{ now, styles, acts }} />
        ) : (
          <h2>{now?.cells ? "Table" : "Insert"}</h2>
        )}
        <button type="button" aria-label="Close the panel" onClick={onClose}>
          <span aria-hidden>
            <X />
          </span>
        </button>
      </header>
      {format && choosing ? (
        <Fonts {...{ now, acts, fonts }} onDone={() => setChoosing(false)} />
      ) : format ? (
        <>
          <Letters {...{ now, acts }} onFonts={() => setChoosing(true)} />
          <Lines {...{ now, acts }} lists />
        </>
      ) : (
        <>
          {now?.cells && <CellTools cells={now.cells} onChoose={acts.cells} />}
          <NewThings
            within={!!now?.cells}
            onLink={() => {
              onClose();
              onLink();
            }}
            onPicture={() => {
              onClose();
              onPicture();
            }}
            onChoose={(put) => {
              put(acts);
              onClose();
            }}
          />
        </>
      )}
    </section>
  );
}
