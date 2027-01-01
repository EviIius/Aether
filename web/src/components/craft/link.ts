import type { Part } from "./parts";

/** What an editor says to the page around it (server/app/craft/frame.js). */
export type Said =
  | { kind: "hello" }
  | { kind: "ready"; version: string }
  | { kind: "dirty"; dirty: boolean }
  | {
      kind: "save";
      name: string;
      /** It's saved as another file, which is the one that's open from then on. */
      as: boolean;
      /** It's a copy, and what's open stays what it is. */
      copy: boolean;
      bytes: ArrayBuffer;
      id?: unknown;
    }
  | { kind: "failed"; error: string }
  | { kind: "kept"; key: string; value: string | null }
  | { kind: "link"; url: string }
  /** He pressed somewhere, or a key: something else may be chosen now. */
  | { kind: "touched" }
  | { kind: "answer"; id: number; result?: unknown; error?: string };

/** And what it's told. */
type Told = {
  start: {
    files: Record<string, Part>;
    kept: Record<string, string>;
    dark: boolean;
    /** A font for the place of its own. */
    own?: { starts: string; size: number; bytes: ArrayBuffer };
  };
  open: { name: string; bytes: ArrayBuffer };
  saved: { id: unknown };
  paint: { dark: boolean };
  /** With `command` it's pressed with ⌘, or Ctrl. */
  press: { key: string; code: string; command?: boolean };
  ask: { id: number; method: string; params: unknown };
};

const LONG = 30_000;

/** The way to an editor in its sealed frame. */
export class Link {
  private asked = new Map<number, (said: Said & { kind: "answer" }) => void>();
  private count = 0;

  constructor(
    private frame: () => HTMLIFrameElement | null,
    private app: string,
    private hear: (said: Said) => void,
  ) {
    window.addEventListener("message", this.heard);
  }

  private heard = ({ data, source, origin }: MessageEvent) => {
    // The frame has no origin of its own, which makes it "null" here.
    if (source !== this.frame()?.contentWindow || origin !== "null") return;
    if (data?.craft !== this.app) return;
    const said = data as Said;
    if (said.kind !== "answer") return this.hear(said);
    this.asked.get(said.id)?.(said);
    this.asked.delete(said.id);
  };

  tell<Kind extends keyof Told>(
    kind: Kind,
    said: Told[Kind],
    give: Transferable[] = [],
  ) {
    this.frame()?.contentWindow?.postMessage({ kind, ...said }, "*", give);
  }

  /** Has it do something, and waits for what comes of it. */
  ask(method: string, params: unknown): Promise<unknown> {
    const id = ++this.count;
    return new Promise((done, fail) => {
      const late = setTimeout(() => {
        this.asked.delete(id);
        fail(new Error("It didn't answer."));
      }, LONG);
      this.asked.set(id, ({ result, error }) => {
        clearTimeout(late);
        if (error === undefined) done(result);
        else fail(new Error(error));
      });
      this.tell("ask", { id, method, params });
    });
  }

  close() {
    window.removeEventListener("message", this.heard);
    this.asked.clear();
  }
}
