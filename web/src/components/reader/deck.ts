import {
  paragraphsOf,
  type ParagraphOp,
  type SlidesModel,
  type ThingOp,
  type WordRun,
} from "@/lib/files";
import { diffParagraphs } from "./changes";
import { normalize } from "./paragraphs";
import { thingOps, wordsOf } from "./things";

/** A deck as it was opened, and what has become of it since: that's what is saved. */

export type Opened = {
  slides: SlidesModel["slides"];
  /** The words of each paragraph, and those that can't be typed into. */
  original: Map<string, WordRun[]>;
  locked: Set<string>;
  /** Its runs as the server told them. */
  runs: Map<string, WordRun[]>;
  /** The paragraphs of each text, by the first of them. */
  own: Map<string, string[]>;
  /** For each paragraph the first of its text, and what it stands in on the slide. */
  homes: Map<string, string>;
  stands: Map<string, string>;
};

export function openedAs({ slides }: SlidesModel): Opened {
  const [original, runs] = [
    new Map<string, WordRun[]>(),
    new Map<string, WordRun[]>(),
  ];
  const [homes, stands] = [
    new Map<string, string>(),
    new Map<string, string>(),
  ];
  const locked = new Set<string>();
  const own = new Map<string, string[]>();
  for (const shape of slides.flatMap(({ shapes }) => shapes))
    for (const { paragraphs = [] } of [
      shape,
      ...(shape.rows ?? []).flatMap((row) => row.cells),
    ]) {
      const ids = paragraphs.flatMap(({ id }) => (id ? [id] : []));
      if (ids[0]) own.set(ids[0], ids);
      for (const id of ids) {
        homes.set(id, ids[0]!);
        stands.set(id, shape.thing ?? "");
      }
    }
  for (const paragraph of slides.flatMap(paragraphsOf)) {
    const { id, end } = paragraph;
    runs.set(id, paragraph.runs);
    // A line without words may say how those will look that come.
    const bare = end && !paragraph.runs.some((run) => run.text);
    original.set(
      id,
      bare ? [{ text: "", as: `${id}:0` }] : normalize(paragraph.runs, {}, id),
    );
    if (paragraph.locked) locked.add(id);
  }
  return { slides, original, locked, runs, own, homes, stands };
}

/** All that has changed since then. `nameOf` is what the server calls a new picture. */
export function deckOps(
  deck: HTMLElement,
  opened: Opened,
  nameOf: (picture: string) => string | undefined,
): (ThingOp | ParagraphOp)[] {
  const { slides, original, locked, own, homes, stands } = opened;
  const things = thingOps(deck, slides, nameOf);
  const gone = new Set(
    things.flatMap((op) => (op.op === "drop_thing" ? [op.id] : [])),
  );
  const blocks = wordsOf(deck, original, own);
  const words = diffParagraphs(blocks, original, locked, undefined, homes);
  return [
    ...things,
    // What was written in something that's gone has gone with it.
    ...words.filter(
      (op) => op.op !== "delete" || !gone.has(stands.get(op.id) ?? ""),
    ),
  ];
}
