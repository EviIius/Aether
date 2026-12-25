import {
  ArrowDown,
  ArrowUp,
  ChevronDown,
  GalleryVertical,
  Image,
  Link2,
  Plus,
  Trash2,
  Type,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { ask } from "@/lib/ask";
import type { SlideOp } from "@/lib/files";
import { Menu, Tools, ToolsPanel, type Swatch } from "./Tools";
import { Things, type Entry } from "./WordInsert";

/** The tools over a deck: those there are for any text, what there is to put on a slide, and what's
 * done to a whole one. On a phone, both are in one panel. */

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

/** The slide that's worked on: which one, of how many, and whether something is being done. */
export type AtSlide = {
  slide: number;
  count: number;
  busy: boolean;
  /** Does something to it, and says which slide to show then. */
  onSlide: (op: SlideOp, next: number) => void;
  /** Puts something on it. */
  onText: () => void;
  onPicture: () => void;
};

type What = "add" | "up" | "down" | "delete";
const MOVES: Entry<What>[] = [
  ["up", "Move up", ArrowUp],
  ["down", "Move down", ArrowDown],
];
const GONE: Entry<What> = ["delete", "Delete slide", Trash2];
type New = "text" | "picture" | "link";
const PUTS: Entry<New>[] = [
  ["text", "Text box", Type],
  ["picture", "Picture", Image],
  ["link", "Link", Link2],
];
const FRESH: Entry<"add"> = ["add", "New slide", GalleryVertical];

/** What can be done to a slide, and what can't be now. */
function useSlide({ slide, count, busy, onSlide }: AtSlide) {
  const off: What[] = [
    ...(slide === 0 ? (["up"] as const) : []),
    ...(slide >= count - 1 ? (["down"] as const) : []),
    ...(count <= 1 ? (["delete"] as const) : []),
  ];
  const move = (to: number) => onSlide({ op: "move_slide", slide, to }, to);
  const act = {
    add: () => onSlide({ op: "add_slide", after: slide }, slide + 1),
    up: () => move(slide - 1),
    down: () => move(slide + 1),
    delete: async () => {
      const sure = await ask({
        title: `Delete slide ${slide + 1}?`,
        confirm: "Delete",
        danger: true,
      });
      if (sure) onSlide({ op: "delete_slide", slide }, Math.max(0, slide - 1));
    },
  };
  const all: What[] = ["add", "up", "down", "delete"];
  return { off: busy ? all : off, act: (what: What) => void act[what]() };
}

/** Puts something new on a slide. A link is made of words that are selected. */
const putter = (at: AtSlide, onLink: () => void) => (what: New) =>
  ({ text: at.onText, picture: at.onPicture, link: onLink })[what]();

type Own = {
  at: AtSlide;
  onLink: () => void;
  /** Whether there are words that a link can be made of. */
  linking: boolean;
};

export function SlideTools({
  at,
  onLink,
  linking,
  ...props
}: Own & Omit<React.ComponentProps<typeof Tools>, "first" | "more">) {
  const { off, act } = useSlide(at);
  return (
    <Tools
      {...props}
      more={
        <>
          <Menu
            label="Insert"
            className="word-more"
            disabled={false}
            kind="new"
            trigger={<Plus aria-hidden />}
          >
            {(close) => (
              <Things
                label="Insert"
                all={PUTS}
                off={linking ? [] : ["link"]}
                onChoose={(what) => {
                  close();
                  putter(at, onLink)(what);
                }}
              />
            )}
          </Menu>
          <span className="reader-tools-rule" aria-hidden />
          <DropdownMenu>
            <DropdownMenuTrigger asChild>
              <Button
                size="sm"
                variant="ghost"
                className="slide-menu"
                disabled={at.busy}
              >
                Slide {at.slide + 1}
                <ChevronDown aria-hidden />
              </Button>
            </DropdownMenuTrigger>
            <DropdownMenuContent align="start">
              <DropdownMenuItem onSelect={() => act("add")}>
                <Plus aria-hidden /> New slide after it
              </DropdownMenuItem>
              {MOVES.map(([what, label, Icon]) => (
                <DropdownMenuItem
                  key={what}
                  disabled={off.includes(what)}
                  onSelect={() => act(what)}
                >
                  <Icon aria-hidden /> {label}
                </DropdownMenuItem>
              ))}
              <DropdownMenuSeparator />
              <DropdownMenuItem
                variant="destructive"
                disabled={off.includes("delete")}
                onSelect={() => act("delete")}
              >
                <Trash2 aria-hidden /> Delete slide {at.slide + 1}
              </DropdownMenuItem>
            </DropdownMenuContent>
          </DropdownMenu>
        </>
      }
    />
  );
}

export function SlidePanel({
  at,
  onLink,
  linking,
  ...props
}: Own &
  Omit<
    React.ComponentProps<typeof ToolsPanel>,
    "styles" | "title" | "children"
  >) {
  const { off, act } = useSlide(at);
  const { onClose } = props;
  return (
    <ToolsPanel {...props} title={`Slide ${at.slide + 1}`}>
      <Things
        label="Insert"
        all={PUTS}
        off={linking ? [] : ["link"]}
        onChoose={(what) => {
          onClose();
          putter(at, onLink)(what);
        }}
      />
      <Things
        label="Slide"
        all={[FRESH, ...MOVES, GONE]}
        off={off}
        lasting
        onChoose={(what) => {
          onClose();
          act(what);
        }}
      />
    </ToolsPanel>
  );
}
