import {
  useCallback,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react";
import type { FilePreview, FileView } from "@/lib/file-drafts";
import { files, type Sheet, type SheetModel } from "@/lib/files";
import { gridOf, planned } from "./sheet";
import { plainFont, SheetPart } from "./SheetCells";
import { drawThing } from "./slide";
import { PLAIN, useSheetFonts } from "./useSheetFonts";

/** How small a table may get so that all of it is seen, and how high a look may be: beside others
 * as high as the first, or at least so high that some rows are seen. */
const SMALLEST = 0.66;
const HIGH = 300;
const LOW = 180;
const NO_VIEWS: FileView[] = [];
const NO_EDITS = new Map<number, undefined>();
const nothing = () => false;

/** What drafted steps come to in a spreadsheet: each chart, pivot table or changed table as a
 * picture of that part of the sheet, drawn as the reader draws it. A tap opens the file there. */
export default function SheetLooks({
  fileRef,
  preview,
  working,
  onOpen,
}: {
  fileRef: string;
  preview: FilePreview;
  working: boolean;
  onOpen: (change: number) => void;
}) {
  const model = preview.model as unknown as SheetModel;
  const views = preview.views ?? NO_VIEWS;
  const box = useRef<HTMLUListElement>(null);
  const [room, setRoom] = useState(0);
  const fonts = useSheetFonts(model);
  useLayoutEffect(() => {
    const element = box.current;
    if (!element) return;
    const measure = () => {
      const { paddingLeft, paddingRight } = getComputedStyle(element);
      setRoom(
        element.clientWidth -
          parseFloat(paddingLeft) -
          parseFloat(paddingRight),
      );
    };
    const observer = new ResizeObserver(measure);
    observer.observe(element);
    measure();
    return () => observer.disconnect();
  }, []);
  const looks = useMemo(() => {
    if (!room || fonts < 0) return [];
    // With more than one, the next one shows beside it.
    const wide = views.length > 1 ? Math.min(room * 0.88, 480) : room;
    return views.flatMap((view) => {
      const sheet = model.sheets.find((one) => one.index === view.sheet);
      return sheet ? [looked(view, sheet, model, wide)] : [];
    });
  }, [views, model, room, fonts]);
  const high =
    looks.length > 1 ? Math.max(LOW, Math.min(HIGH, looks[0].height)) : HIGH;
  const several = model.sheets.filter((sheet) => !sheet.hidden).length > 1;
  return (
    <ul
      ref={box}
      className="sheet-looks"
      aria-label="How it will look"
      aria-busy={working}
      data-working={working || undefined}
      data-one={views.length === 1 || undefined}
    >
      {looks.map((look) => {
        const { view, sheet } = look;
        return (
          <li key={`${view.kind}:${view.sheet}:${view.area.join()}`}>
            <button
              type="button"
              aria-label={`${SAID[view.kind]} on ${sheet.name}: see it in the file`}
              onClick={() => onOpen(view.changes[0])}
            >
              {look.chart ? (
                <Drawn look={look} fileRef={fileRef} />
              ) : (
                <Cells look={look} high={high} fileRef={fileRef} />
              )}
            </button>
            {several && <span>{sheet.name}</span>}
          </li>
        );
      })}
    </ul>
  );
}

const SAID: Record<FileView["kind"], string> = {
  chart: "The chart",
  pivot: "The pivot table",
  cells: "The table",
};

interface Look {
  view: FileView;
  sheet: Sheet;
  chart?: NonNullable<Sheet["drawings"]>[number];
  plan?: ReturnType<typeof planned>;
  scale: number;
  /** How large all of it is, and how wide it may get. */
  width: number;
  height: number;
  wide: number;
}

function looked(
  view: FileView,
  sheet: Sheet,
  model: SheetModel,
  wide: number,
): Look {
  const [top, left, bottom, right] = view.area;
  const chart =
    view.kind === "chart"
      ? sheet.drawings?.find((one) => one.at[0] === top && one.at[2] === left)
      : undefined;
  if (chart) {
    // Its size is in points.
    const [w, h] = [(chart.w * 4) / 3, (chart.h * 4) / 3];
    const scale = Math.min(1.1, wide / w, HIGH / h);
    const size = { width: w * scale, height: h * scale };
    return { view, sheet, chart, scale, wide, ...size };
  }
  const grid = gridOf(sheet, model.styles, model.plain ?? PLAIN);
  const { xs } = planned(grid);
  const scale = Math.min(
    1,
    Math.max(SMALLEST, wide / (xs[right + 1] - xs[left])),
  );
  const plan = planned(grid, scale);
  const size = {
    width: plan.xs[right + 1] - plan.xs[left],
    height: plan.ys[bottom + 1] - plan.ys[top],
  };
  return { view, sheet, plan, scale, wide, ...size };
}

/** A part of a sheet. */
function Cells({
  look: { view, plan, width, height, wide },
  high,
  fileRef,
}: {
  look: Look;
  high: number;
  fileRef: string;
}) {
  const [top, left, bottom, right] = view.area;
  const picture = useCallback(
    (part: string) => files.picture(fileRef, part),
    [fileRef],
  );
  if (!plan) return null;
  return (
    <Frame
      width={Math.min(width, wide)}
      height={Math.min(height, high)}
      across={width > wide + 1}
      down={height > high + 1 || view.more}
    >
      <div
        className="sheet-cells"
        style={{
          ...plainFont(plan),
          left: -plan.xs[left],
          top: -plan.ys[top],
        }}
      >
        <SheetPart
          plan={plan}
          r1={top}
          r2={bottom}
          c1={left}
          c2={right}
          edits={NO_EDITS}
          picture={picture}
          holds={nothing}
        />
      </div>
    </Frame>
  );
}

/** A chart by itself, as large as there's room for. */
function Drawn({
  look: { chart, scale, width, height },
  fileRef,
}: {
  look: Look;
  fileRef: string;
}) {
  const box = useRef<HTMLDivElement>(null);
  useLayoutEffect(() => {
    if (chart)
      box.current?.replaceChildren(
        drawThing(chart, (part) => files.picture(fileRef, part)),
      );
  }, [chart, fileRef]);
  return (
    <Frame width={width} height={height}>
      <div
        ref={box}
        className="sheet-look-chart"
        style={{ transform: `scale(${scale})` }}
      />
    </Frame>
  );
}

function Frame({
  width,
  height,
  across = false,
  down = false,
  children,
}: {
  width: number;
  height: number;
  /** There's more to the right, or below. */
  across?: boolean;
  down?: boolean;
  children: ReactNode;
}) {
  return (
    <div
      className="sheet-look"
      style={{ width, height }}
      data-across={across || undefined}
      data-down={down || undefined}
      aria-hidden
    >
      {children}
    </div>
  );
}
