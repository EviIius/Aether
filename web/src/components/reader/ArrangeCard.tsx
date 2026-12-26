import {
  AlignCenterHorizontal,
  AlignCenterVertical,
  AlignEndHorizontal,
  AlignEndVertical,
  AlignHorizontalSpaceAround,
  AlignStartHorizontal,
  AlignStartVertical,
  AlignVerticalSpaceAround,
  ArrowDown,
  ArrowUp,
  BringToFront,
  ChevronLeft,
  SendToBack,
  type LucideIcon,
} from "lucide-react";
import { IconButton } from "@/components/app/IconButton";
import type { Edges } from "./boxes";
import type { Layer } from "./things";
import type { Side } from "./together";

/** How what's chosen on a slide stands: in line with the slide or, if it's several, with each
 * other; and over or under what else there is. In the card beside it (ThingLayer.tsx), in place of
 * what else there is to do to it. */

type Way = keyof Edges;

const SIDES: [label: string, way: Way, side: Side, icon: LucideIcon][] = [
  ["Align left", "x", 0, AlignStartVertical],
  ["Align center", "x", 1, AlignCenterVertical],
  ["Align right", "x", 2, AlignEndVertical],
  ["Align top", "y", 0, AlignStartHorizontal],
  ["Align middle", "y", 1, AlignCenterHorizontal],
  ["Align bottom", "y", 2, AlignEndHorizontal],
];
const SPREADS: [label: string, way: Way, icon: LucideIcon][] = [
  ["Distribute horizontally", "x", AlignHorizontalSpaceAround],
  ["Distribute vertically", "y", AlignVerticalSpaceAround],
];
const LAYERS: [label: string, to: Layer, icon: LucideIcon][] = [
  ["Bring to front", "front", BringToFront],
  ["Bring forward", "forward", ArrowUp],
  ["Send backward", "backward", ArrowDown],
  ["Send to back", "back", SendToBack],
];

export function ArrangeCard({
  count,
  still,
  layers,
  onRow,
  onSpread,
  onLay,
  onBack,
}: {
  /** How many are chosen. */
  count: number;
  /** They stay where they are. */
  still: boolean;
  /** Which ways there are for them to go among the others. */
  layers: Layer[];
  onRow: (way: Way, side: Side) => void;
  onSpread: (way: Way) => void;
  onLay: (to: Layer) => void;
  onBack: () => void;
}) {
  return (
    <div className="arrange-card" role="group" aria-label="Arrange">
      <header>
        <button type="button" className="word-back" onClick={onBack}>
          <ChevronLeft aria-hidden />
          Arrange
        </button>
        <span>{count > 1 ? `${count} together` : "On the slide"}</span>
      </header>
      <div className="arrange-rows">
        {SIDES.map(([label, way, side, Icon]) => (
          <IconButton
            key={label}
            label={label}
            disabled={still}
            onClick={() => onRow(way, side)}
          >
            <Icon />
          </IconButton>
        ))}
        {SPREADS.map(([label, way, Icon]) => (
          <IconButton
            key={label}
            label={label}
            disabled={still || count < 3}
            onClick={() => onSpread(way)}
          >
            <Icon />
          </IconButton>
        ))}
        {LAYERS.map(([label, to, Icon]) => (
          <IconButton
            key={label}
            label={label}
            disabled={!layers.includes(to)}
            onClick={() => onLay(to)}
          >
            <Icon />
          </IconButton>
        ))}
      </div>
    </div>
  );
}
