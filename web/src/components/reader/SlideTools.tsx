import { Plus, Table } from "lucide-react";
import type { Cells } from "./cells";
import { Puts, SlideActs, type AtSlide } from "./SlideMenu";
import { Menu, Tools, ToolsPanel, type Swatch } from "./Tools";
import { CellTools } from "./WordInsert";

/** The tools over a deck: those there are for any text, what there is to put on a slide, and what's
 * done to a whole one (SlideMenu.tsx). On a phone, both are in one panel. */

/** The colours of a slide's theme, as letters can have them: that of its ground, for words on
 * something dark, and those it accents things with. */
export const colorsOf = (palette: string[] = []): Swatch[] => {
  const [ground, , , , ...accents] = palette;
  if (!ground) return [];
  return [
    ["", "Automatic"],
    [ground, "Background"],
    ...accents.map((color, at): Swatch => [color, `Accent ${at + 1}`]),
  ];
};

type Own = {
  at: AtSlide;
  onLink: () => void;
  /** Whether there are words that a link can be made of. */
  linking: boolean;
  /** To the row and the column of the cell that the caret is in. */
  onCells: (what: Cells) => void;
};

const nameOf = ({ slide, count }: AtSlide) =>
  count ? `Slide ${slide + 1}` : "Slides";

export function SlideTools({
  at,
  onLink,
  linking,
  onCells,
  ...props
}: Own & Omit<React.ComponentProps<typeof Tools>, "first" | "more">) {
  const cells = props.now?.cells;
  return (
    <Tools
      {...props}
      more={
        <>
          <Menu
            label="Insert"
            className="word-more"
            disabled={!at.count}
            kind="new"
            trigger={<Plus aria-hidden />}
          >
            {(onDone) => <Puts {...{ at, linking, onLink, onDone }} />}
          </Menu>
          {cells && (
            <Menu
              label="Table"
              className="word-more"
              disabled={false}
              kind="things"
              trigger={<Table aria-hidden />}
            >
              {(close) => (
                <CellTools
                  cells={cells}
                  onChoose={(what) => {
                    close();
                    onCells(what);
                  }}
                />
              )}
            </Menu>
          )}
          <span className="reader-tools-rule" aria-hidden />
          <Menu
            label={nameOf(at)}
            className="word-more slide-menu"
            disabled={false}
            kind="slides"
            trigger={<span>{nameOf(at)}</span>}
          >
            {(onDone) => <SlideActs {...{ at, onDone }} />}
          </Menu>
        </>
      }
    />
  );
}

export function SlidePanel({
  at,
  onLink,
  linking,
  onCells,
  ...props
}: Own &
  Omit<
    React.ComponentProps<typeof ToolsPanel>,
    "styles" | "title" | "children"
  >) {
  const { onClose: onDone, now } = props;
  return (
    <ToolsPanel {...props} title={now?.cells ? "Table" : nameOf(at)}>
      {now?.cells && <CellTools cells={now.cells} onChoose={onCells} />}
      {!!at.count && <Puts {...{ at, linking, onLink, onDone }} folded />}
      <SlideActs {...{ at, onDone }} />
    </ToolsPanel>
  );
}
