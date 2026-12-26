import {
  useCallback,
  useEffect,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
  type RefObject,
} from "react";
import { rangeIn } from "./lines";

/** Undo and redo for text that's typed into where it's drawn (Word pages, slides), and for what
 * stands on slides. A browser has
 * that too, but it only knows of what it did itself: once the words have been laid on other pages
 * they aren't where it left them, and it puts back less than it took. Here everything that changes
 * in the text is noted, what's typed as well as how it's laid, and gone back through from the last
 * to the first. What's there then is the text as it was. */

/** So long without a letter, and what comes after is taken back by itself. */
const PAUSE = 900;
/** As many steps are kept. */
const MOST = 500;

/** What was selected: from where to where. */
type Spot = [Node, number, Node, number];

type Step = {
  changes: MutationRecord[];
  kind?: string;
  from: Spot | null;
  to: Spot | null;
  /** When it was added to last; 0 once nothing is any more. */
  at: number;
};

/** What the reader itself notes on the words it shows. */
const ASIDE = new Set([
  ...["data-open", "data-found", "data-picked", "data-chosen", "inputmode"],
]);

/** What goes together in one step when it's done without a pause. */
const KINDS: [string, RegExp][] = [
  [
    "type",
    /^insert(Text|CompositionText|FromComposition|ReplacementText|Paragraph|LineBreak)$/,
  ],
  ["delete", /^delete.*(Backward|Forward)$/],
  ["drag", /^(deleteByDrag|insertFromDrop)$/],
  ["nudge", /^nudge$/],
];
const kindOf = (type: string) =>
  KINDS.find(([, types]) => types.test(type))?.[0];
/** The end of a paragraph is one of a step too. */
const ENDS = /^insert(Paragraph|LineBreak)$/;

export class Steps {
  private done: Step[] = [];
  private undone: Step[] = [];
  /** What has changed since the last step without being one: how the words are laid. */
  private loose: MutationRecord[] = [];
  /** How many of those there were when it was laid last. */
  private calm = 0;
  /** The step that's being made. */
  private making: { changes: MutationRecord[]; from: Spot | null } | null =
    null;
  /** Everything until it's let go is one step. */
  private held = false;
  private watch: MutationObserver | null = null;
  private watched = new Set<Node>();

  /** `roots` are the texts that are typed into, or all that's changed in. What's said of those
   * themselves isn't of the text. */
  constructor(private roots: () => HTMLElement[]) {}

  get can() {
    return { undo: this.done.length > 0, redo: this.undone.length > 0 };
  }

  /** The text is another one now. */
  forget() {
    this.watch?.disconnect();
    this.watch = null;
    this.done = [];
    this.undone = [];
    this.loose = [];
    this.calm = 0;
    this.making = null;
    this.held = false;
  }

  /** Whether something is being done right now. */
  get busy() {
    return this.held;
  }

  /** Something may be done to the text now. */
  begin() {
    if (this.held) return;
    if (!this.watch) {
      this.watch = new MutationObserver((records) => this.note(records));
      this.watched = new Set(this.roots());
      for (const root of this.watched)
        this.watch.observe(root, {
          attributeOldValue: true,
          characterDataOldValue: true,
          childList: true,
          subtree: true,
        });
    }
    this.settle();
    this.making = { changes: [], from: this.spot() };
  }

  /** It has been done, if anything has changed. */
  end(type: string) {
    if (this.held) return;
    this.take();
    // Some things a browser does without having asked.
    const making = this.making ?? {
      changes: this.loose.splice(this.calm),
      from: null,
    };
    if (!making.changes.length) return;
    this.making = null;
    const kind = kindOf(type);
    const now = performance.now();
    const last = this.done.at(-1);
    if (last) add(last.changes, this.loose);
    this.loose = [];
    this.calm = 0;
    if (kind && last?.kind === kind && now - last.at < PAUSE) {
      add(last.changes, making.changes);
      last.at = now;
      last.to = null;
    } else {
      if (last) last.changes = squeezed(last.changes);
      this.done.push({ ...making, kind, to: null, at: now });
      if (this.done.length > MOST) this.done.shift();
    }
    this.undone = [];
    if (ENDS.test(type)) this.part();
  }

  /** Does something as one step, in however many it's done. */
  whole(type: string, work: () => void) {
    if (this.held) return work();
    this.hold();
    try {
      work();
    } finally {
      this.release(type);
    }
  }
  hold() {
    this.begin();
    this.held = true;
  }
  release(type: string) {
    this.held = false;
    this.end(type);
  }
  /** What was being done isn't to be, after all. */
  leave() {
    this.take();
    back(this.making?.changes ?? []);
    this.watch?.takeRecords();
    this.making = null;
    this.held = false;
  }

  /** What's typed next is a step of its own. */
  part() {
    const last = this.done.at(-1);
    if (last) last.at = 0;
  }

  /** The text has been laid. */
  rest() {
    if (this.held) return;
    this.settle();
    this.calm = this.loose.length;
    const last = this.done.at(-1);
    if (last) last.to ??= this.spot();
  }

  /** Says whether there was anything to go back to. */
  undo() {
    if (this.held || !this.done.length) return false;
    this.rest();
    const step = this.done.pop()!;
    // How it was laid belongs to it, unless that was after another one was taken back: doing that
    // again begins with the text as it was then.
    if (this.undone.length) this.drop();
    else add(step.changes, this.loose);
    this.turn(step, this.undone, step.from);
    return true;
  }

  redo() {
    if (this.held || !this.undone.length) return false;
    this.rest();
    this.drop();
    const step = this.undone.pop()!;
    this.turn(step, this.done, step.to);
    return true;
  }

  /** Goes back to where the last step was over. */
  private drop() {
    back(this.loose);
    this.watch!.takeRecords();
  }

  /** Goes back through a step, and what that changes is how to do it again. */
  private turn(step: Step, onto: Step[], spot: Spot | null) {
    this.loose = [];
    this.calm = 0;
    back(step.changes);
    const changes = this.kept(this.watch!.takeRecords());
    onto.push({ ...step, changes, at: 0 });
    this.part();
    this.select(spot);
    if (!spot) this.place = seenOf(step.changes);
  }

  private take() {
    if (this.watch) this.note(this.watch.takeRecords());
  }
  /** What has changed without a step having come of it. */
  private settle() {
    this.take();
    if (this.making) add(this.loose, this.making.changes);
    this.making = null;
  }
  private note(records: MutationRecord[]) {
    const { changes } = this.making ?? { changes: this.loose };
    add(changes, this.kept(records));
  }
  private kept(records: MutationRecord[]) {
    return records.filter(
      ({ attributeName: name, target }) =>
        !name || !(ASIDE.has(name) || this.watched.has(target)),
    );
  }

  private spot(): Spot | null {
    for (const root of this.roots()) {
      const at = rangeIn(root);
      if (at)
        return [
          at.startContainer,
          at.startOffset,
          at.endContainer,
          at.endOffset,
        ];
    }
    return null;
  }

  /** Where the last step was that's been taken back or done again, when there's no caret in it
   * now. */
  place: Element | null = null;

  private select(spot: Spot | null) {
    this.place = null;
    if (!spot) return;
    const [from, start, to, end] = spot;
    const root = this.roots().find((one) => one.contains(from));
    if (!root?.contains(to)) return;
    // Only where something is typed: a phone would show its keyboard.
    if (!root.contains(document.activeElement)) {
      const at = from instanceof Element ? from : from.parentElement!;
      this.place = at.closest("p") ?? at;
      return;
    }
    const long = (node: Node) =>
      node instanceof CharacterData ? node.length : node.childNodes.length;
    getSelection()?.setBaseAndExtent(
      from,
      Math.min(start, long(from)),
      to,
      Math.min(end, long(to)),
    );
  }
}

/** What there is to see of a step: the first that was changed, or what's beside it now. */
function seenOf([first]: MutationRecord[]) {
  if (!first) return null;
  const { target, addedNodes, removedNodes, nextSibling, previousSibling } =
    first;
  const near = [
    ...[...addedNodes, ...removedNodes, nextSibling, previousSibling],
    target,
  ].find((one) => one?.isConnected);
  return near instanceof Element ? near : (near?.parentElement ?? null);
}

/** Puts some at the end of others. A long text can have more than a call takes at once. */
function add<T>(all: T[], more: T[]) {
  for (const one of more) all.push(one);
}

/** Without what's of no use for going back: of an attribute or a text that changed often, only
 * what it was at first. */
function squeezed(changes: MutationRecord[]) {
  const seen = new Map<Node, Set<string>>();
  return changes.filter(({ type, target, attributeName }) => {
    if (type === "childList") return true;
    const names = seen.get(target) ?? new Set();
    const name = attributeName ?? "";
    if (names.has(name)) return false;
    seen.set(target, names.add(name));
    return true;
  });
}

/** Takes changes back, from the last to the first: each finds everything as it left it. */
function back(changes: MutationRecord[]) {
  for (let at = changes.length - 1; at >= 0; at--) {
    const change = changes[at]!;
    const { type, target, oldValue, attributeName: name } = change;
    if (type === "characterData") (target as CharacterData).data = oldValue!;
    else if (type === "attributes") {
      const element = target as Element;
      if (oldValue === null) element.removeAttribute(name!);
      else element.setAttribute(name!, oldValue);
    } else {
      for (const node of change.addedNodes)
        if (node.parentNode === target) target.removeChild(node);
      const { nextSibling: next, previousSibling: last } = change;
      const before =
        next?.parentNode === target
          ? next
          : last?.parentNode === target
            ? last.nextSibling
            : null;
      for (const node of change.removedNodes) target.insertBefore(node, before);
    }
  }
}

export const FIELDS = "input, textarea, select, [contenteditable=true]";
export const MAC = /Mac|iPhone|iPad/.test(navigator.platform);

/** The keys, buttons and gestures for it. `after` puts right what else has to be once the text is
 * as it was. */
export function useSteps(
  root: RefObject<HTMLElement | null>,
  roots: () => HTMLElement[],
  after: (place: Element | null) => void,
) {
  const [can, setCan] = useState({ undo: false, redo: false });
  const now = useRef({ roots, after });
  useLayoutEffect(() => {
    now.current = { roots, after };
  });
  const [steps] = useState(() => new Steps(() => now.current.roots()));
  const tell = useCallback(() => {
    const { undo, redo } = steps.can;
    setCan((old) =>
      old.undo === undo && old.redo === redo ? old : { undo, redo },
    );
  }, [steps]);
  const turn = useCallback(
    (way: "undo" | "redo") => {
      if (!steps[way]()) return;
      now.current.after(steps.place);
      steps.rest();
      tell();
    },
    [steps, tell],
  );
  const forget = useCallback(() => {
    steps.forget();
    tell();
  }, [steps, tell]);
  const whole = useCallback(
    (type: string, work: () => void) => {
      steps.whole(type, work);
      tell();
    },
    [steps, tell],
  );
  const rest = useCallback(() => steps.rest(), [steps]);
  /** One step that takes a while, as something is pulled across the page: until it's let go, or
   * left as it was. */
  const holding = useMemo(
    () => ({
      begin: () => steps.hold(),
      end: (type?: string) => {
        if (type) steps.release(type);
        else steps.leave();
        tell();
      },
    }),
    [steps, tell],
  );

  useEffect(() => {
    const element = root.current;
    if (!element) return;
    const controller = new AbortController();
    const { signal } = controller;
    const on = <K extends keyof HTMLElementEventMap>(
      type: K,
      listener: (event: HTMLElementEventMap[K]) => void,
    ) => element.addEventListener(type, listener, { capture: true, signal });
    on("beforeinput", (event) => {
      // Asked for by a menu or a gesture: what the browser would do is something else.
      const way = /^history(Undo|Redo)$/.exec(event.inputType)?.[1];
      if (!way) return steps.begin();
      if (steps.busy) return;
      event.preventDefault();
      turn(way.toLowerCase() as "undo" | "redo");
    });
    on("input", (event) => {
      if ((event as InputEvent).isComposing) return;
      steps.end((event as InputEvent).inputType);
      tell();
    });
    on("compositionstart", () => steps.hold());
    on("compositionend", () => {
      steps.release("insertText");
      tell();
    });
    on("pointerdown", () => steps.part());
    on("keydown", ({ key }) => {
      if (/^(Arrow|Page|Home|End|Tab)/.test(key)) steps.part();
    });
    const keys = (event: KeyboardEvent) => {
      if (!(event.metaKey || event.ctrlKey) || event.altKey) return;
      const key = event.key.toLowerCase();
      const again = key === "y" && !MAC;
      if (key !== "z" && !again) return;
      const at = event.target instanceof Element ? event.target : null;
      if (!element.contains(at) && at?.closest(FIELDS)) return;
      event.preventDefault();
      turn(again || event.shiftKey ? "redo" : "undo");
    };
    addEventListener("keydown", keys, { signal });
    return () => controller.abort();
  }, [root, steps, turn, tell]);

  return { can, turn, whole, rest, forget, holding };
}
