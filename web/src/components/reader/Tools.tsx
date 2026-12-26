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
import type { Inked } from "@/lib/files";
import { segments } from "@/lib/segments";
import type { Kind } from "./dressing";
import { fontStack, type Fonts as Offered } from "./fonts";
import { sizeAfter, type Mark, type Shown } from "./format";
import type { Picture } from "./pictures";
import type { Panel } from "./useTools";

/** The tools over a text: a document's (WordTools.tsx) and a deck's (SlideTools.tsx). On a computer
 * they're in a row, with what's needed less often in two menus: how letters look, and how
 * paragraphs stand. On a phone those are in a panel that takes the place of the keyboard, so that
 * the words stay in view while they change. */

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
  list: (kind: Kind) => void;
  align: (side: string) => void;
  indent: (step: 1 | -1) => void;
  line: (line: number) => void;
  /** A link of what's selected or that the caret is in, or else of these words. */
  link: (address: string, words?: string) => void;
  unlink: () => void;
};
export type Now = Shown & {
  /** How many rows and columns are selected, in a table. */
  cells?: [number, number];
  /** The picture that's selected by itself. */
  picture?: Picture | null;
};
/** A colour, and what it's called. */
export type Swatch = [colour: string, name: string];
export type Props = {
  /** How what's selected looks. Nothing while the caret isn't in the text. */
  now: Now | null;
  fonts: Offered;
  acts: Acts;
  /** The colours letters can have, if those aren't the usual ones. */
  colors?: Swatch[];
};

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

export function Swatches({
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
function Fonts({ now, acts, fonts, onDone }: Props & { onDone: () => void }) {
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
function LettersMenu(props: Props) {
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
  colors = COLORS,
  onFonts,
}: Omit<Props, "fonts"> & { onFonts: () => void }) {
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
          all={colors}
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
}: Omit<Props, "fonts"> & { lists?: boolean }) {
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
export function Menu({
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
  kind?: "list" | "things" | "new" | "slides";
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
export function Tools({
  now,
  fonts,
  acts,
  colors,
  phone,
  panel,
  onPanel,
  can,
  turn,
  first,
  more,
  children,
}: Props & {
  phone: boolean;
  /** What the phone's panel shows, if it's there. */
  panel: Panel | null;
  onPanel: (which: Panel) => void;
  can: { undo: boolean; redo: boolean };
  turn: (way: "undo" | "redo") => void;
  /** What comes first on a computer, and what comes last: the styles there are, and what there is
   * to put in. */
  first?: ReactNode;
  more?: ReactNode;
  /** What else there is for this file. */
  children?: ReactNode;
}) {
  const idle = !now;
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
          {first && (
            <>
              {first}
              <span className="reader-tools-rule" aria-hidden />
            </>
          )}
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
            {() => <LettersMenu {...{ now, acts, fonts, colors }} />}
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
          {more}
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
export function ToolsPanel({
  which,
  now,
  fonts,
  acts,
  colors,
  onClose,
  styles,
  title,
  children,
}: Props & {
  which: Panel;
  onClose: () => void;
  /** The styles there are to choose from. */
  styles?: ReactNode;
  /** What there is to put in, and what that's called. */
  title: string;
  children: ReactNode;
}) {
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
        ) : (
          (format && styles) || <h2>{format ? "Format" : title}</h2>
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
          <Letters
            {...{ now, acts, colors }}
            onFonts={() => setChoosing(true)}
          />
          <Lines {...{ now, acts }} lists />
        </>
      ) : (
        children
      )}
    </section>
  );
}
