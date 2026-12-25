import { Check, Plus, Table } from "lucide-react";
import type { WordStyle } from "@/lib/files";
import { fontStack } from "./fonts";
import {
  Menu,
  Tools,
  ToolsPanel,
  type Acts,
  type Now,
  type Props as Usual,
} from "./Tools";
import type { WordActs } from "./word-acts";
import { CellTools, NewThings } from "./WordInsert";

/** The tools over a document: those there are for any text, with its styles before them and what
 * there is to put into it after. */

type Props = Omit<Usual, "acts"> & {
  styles: WordStyle[];
  acts: Acts & WordActs;
};
/** Has a link be written, or a picture be chosen. */
type Asks = { onLink: () => void; onPicture: () => void };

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

function Styles({
  now,
  styles,
  onChoose,
}: {
  now: Now | null;
  styles: WordStyle[];
  onChoose: (id: string) => void;
}) {
  const offered = styles.filter(({ listed, hidden }) => !listed && !hidden);
  const own = offered.findIndex(({ name }) => !USUAL.test(name));
  return (
    <ul className="word-styles">
      {offered.map((style, at) => (
        <li key={style.id} data-own={at === own || undefined}>
          <button
            type="button"
            aria-pressed={now?.style === style.id}
            onClick={() => onChoose(style.id)}
          >
            <Sample style={style} />
            <Check aria-hidden />
          </button>
        </li>
      ))}
    </ul>
  );
}

export function WordTools({
  styles,
  onLink,
  onPicture,
  ...props
}: Props & Asks & Omit<React.ComponentProps<typeof Tools>, "first" | "more">) {
  const { now, acts } = props;
  const idle = !now;
  const style = styles.find(({ id }) => id === now?.style);
  const first = (
    <Menu
      label={`Style: ${style ? nameOf(style) : "several"}`}
      className="word-style"
      disabled={idle}
      kind="list"
      trigger={<span>{style ? nameOf(style) : now ? "Several" : "Style"}</span>}
    >
      {(close) => (
        <Styles
          {...{ now, styles }}
          onChoose={(id) => {
            close();
            acts.style(id);
          }}
        />
      )}
    </Menu>
  );
  const more = (
    <>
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
    </>
  );
  return <Tools {...props} first={first} more={more} />;
}

/** The same in the panel of a phone. */
export function WordPanel({
  styles,
  onLink,
  onPicture,
  ...props
}: Props &
  Asks &
  Omit<
    React.ComponentProps<typeof ToolsPanel>,
    "styles" | "title" | "children"
  >) {
  const { now, acts, onClose } = props;
  return (
    <ToolsPanel
      {...props}
      styles={<Styles {...{ now, styles }} onChoose={acts.style} />}
      title={now?.cells ? "Table" : "Insert"}
    >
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
    </ToolsPanel>
  );
}
