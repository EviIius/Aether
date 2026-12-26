import type {
  ParagraphOp,
  Slide,
  SlideFrom,
  SlideOp,
  SlidesModel,
  ThingOp,
  WordRun,
} from "@/lib/files";
import { diffParagraphs } from "./changes";
import { figuresIn, isAdded, nameOf, surfaceOf } from "./figures";
import { normalize } from "./paragraphs";
import { isSeat } from "./slide";
import { thingOps, wordsOf } from "./things";

/** A deck as it was opened, and what has become of it since: that's what is saved. */

export class Opened {
  /** The slides, by what they're called; and those that were added, by what they began as. */
  readonly slides = new Map<string, Slide>();
  readonly added = new Map<string, SlideFrom>();
  /** The words of each paragraph, and those that can't be typed into. */
  readonly original = new Map<string, WordRun[]>();
  readonly locked = new Set<string>();
  /** Its runs as the server told them. */
  readonly runs = new Map<string, WordRun[]>();
  /** The paragraphs of each text, by the first of them. */
  readonly own = new Map<string, string[]>();
  /** For each paragraph the first of its text, what it stands in, and its slide. */
  private readonly homes = new Map<string, string>();
  private readonly stands = new Map<string, string>();
  private readonly on = new Map<string, string>();
  /** The first of those that are in a cell. */
  private readonly celled = new Set<string>();

  constructor(
    readonly ref: string,
    { version, slides }: SlidesModel,
  ) {
    this.version = version;
    slides.forEach((slide, at) => this.learn(String(at), slide));
  }
  readonly version: string;

  /** What's on a slide, as it was opened or as it began. */
  learn(name: string, slide: Slide, from?: SlideFrom) {
    this.slides.set(name, slide);
    if (from) this.added.set(name, from);
    for (const shape of slide.shapes) {
      // A place for a picture isn't written in.
      if (isSeat(shape)) continue;
      for (const text of [
        shape,
        ...(shape.rows ?? []).flatMap((row) => row.cells),
      ]) {
        const known = (text.paragraphs ?? []).filter(({ id }) => id);
        const [first] = known;
        if (!first) continue;
        if (text !== shape) this.celled.add(first.id);
        this.own.set(
          first.id,
          known.map(({ id }) => id),
        );
        for (const { id, runs, end, locked, bold, italic } of known) {
          this.homes.set(id, first.id);
          this.stands.set(id, shape.thing ?? "");
          this.on.set(id, name);
          this.runs.set(id, runs);
          // A line without words may say how those will look that come.
          const bare = end && !runs.some((run) => run.text);
          this.original.set(
            id,
            bare
              ? [{ b: bold, i: italic, ...end, text: "", as: `${id}:0` }]
              : normalize(runs, {}, id),
          );
          if (locked) this.locked.add(id);
        }
      }
    }
  }

  /** How the slides that were added begin, for the server to know what's on them. */
  begun(names: Iterable<string>): SlideOp[] {
    return [...names].flatMap((id) => {
      const from = this.added.get(id);
      return from ? [{ op: "new_slide" as const, id, ...from }] : [];
    });
  }

  /** All that has changed since then. `taken` is what the server calls a new picture. */
  changes(
    deck: HTMLElement,
    taken: (picture: string) => string | undefined,
  ): (SlideOp | ThingOp | ParagraphOp)[] {
    const figures = figuresIn(deck);
    const names = figures.map(nameOf);
    const here = new Set(names);
    const things = figures.flatMap((figure) => {
      const name = nameOf(figure);
      return thingOps(name, surfaceOf(figure), this.slides.get(name)!, taken);
    });
    // What was written on a slide that's gone, or in something or a cell that is, has gone with it.
    const gone = new Set(
      things.flatMap((op) => (op.op === "drop_thing" ? [op.id] : [])),
    );
    const cells = new Set(
      [...deck.querySelectorAll<HTMLElement>(".slide-cell[data-is]")].map(
        ({ dataset }) => dataset.cell,
      ),
    );
    const isHere = (id: string) => {
      const home = this.homes.get(id)!;
      return (
        here.has(this.on.get(id)!) &&
        !gone.has(this.stands.get(id)!) &&
        (cells.has(home) || !this.celled.has(home))
      );
    };
    const original = new Map([...this.original].filter(([id]) => isHere(id)));
    const blocks = wordsOf(deck, this.original, this.own);
    const words = diffParagraphs(
      blocks,
      original,
      this.locked,
      undefined,
      this.homes,
    );
    const old = [...this.slides.keys()].filter((name) => !isAdded(name));
    const added = names.filter(isAdded);
    const usual = [...old.filter((name) => here.has(name)), ...added];
    return [
      ...this.begun(added),
      ...things,
      ...words,
      ...old
        .filter((name) => !here.has(name))
        .map((slide) => ({ op: "drop_slide" as const, slide })),
      ...(usual.join() === names.join()
        ? []
        : [{ op: "order_slides" as const, all: names }]),
    ];
  }
}
