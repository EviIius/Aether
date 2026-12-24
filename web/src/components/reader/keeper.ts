import { useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";

/** So long after the last letter it's saved, and at the latest so long after the first. */
const PAUSE = 1200;
const LONGEST = 8000;
/** A large file takes a while: it isn't saved more often than that lets it. */
const SLOWEST = 15_000;
const AGAIN = 2500;
const MINUTE = 60_000;

/** Nothing typed yet, typed and on its way, there, or not there: it goes on trying. */
export type Keeping = "" | "saving" | "saved" | "failed";

/** Saves by itself what's typed into an open file, one save after the other (what saves settings is
 * lib/autosave.ts). `save` puts away the file as it is, and says whether that's all: a cell that's
 * half typed isn't in it yet, but with `last`, as the file is being left. */
export class Keeper {
  private changed = 0;
  private saved = 0;
  /** When the first change came that isn't saved. */
  private since = 0;
  private pause = PAUSE;
  private failures = 0;
  private timer: ReturnType<typeof setTimeout> | undefined;
  private running: Promise<"all" | "some" | "none"> | null = null;

  constructor(
    private readonly save: (last: boolean) => Promise<boolean>,
    private readonly tell: (state: Keeping) => void,
  ) {}

  /** Something has been typed. */
  touch() {
    this.changed++;
    const now = performance.now();
    this.since ||= now;
    const rest = this.since + Math.max(LONGEST, this.pause) - now;
    this.wait(Math.max(0, Math.min(this.pause, rest)));
    if (!this.failures) this.tell("saving");
  }

  /** Saves what there is now. Says whether that worked. */
  async flush(last = false): Promise<boolean> {
    clearTimeout(this.timer);
    while (this.running) await this.running;
    if (this.changed === this.saved) return true;
    this.running = this.once(last);
    const done = await this.running;
    this.running = null;
    if (this.changed === this.saved) this.tell("saved");
    else if (done === "none") {
      this.tell("failed");
      this.wait(Math.min(MINUTE, AGAIN * 2 ** (this.failures - 1)));
    } else {
      this.tell("saving");
      // What's half typed is saved once it's done.
      if (done === "all") this.wait(this.pause);
    }
    return done !== "none";
  }

  private async once(last: boolean) {
    const upTo = this.changed;
    const began = performance.now();
    this.since = 0;
    let all: boolean;
    try {
      all = await this.save(last);
    } catch {
      this.failures++;
      return "none";
    }
    this.failures = 0;
    if (all) this.saved = upTo;
    const took = performance.now() - began;
    this.pause = Math.min(SLOWEST, Math.max(PAUSE, 3 * took));
    return all ? "all" : "some";
  }

  private wait(time: number) {
    clearTimeout(this.timer);
    this.timer = setTimeout(() => void this.flush(), time);
  }

  /** The file is drawn anew: nothing typed is left. */
  forget() {
    clearTimeout(this.timer);
    this.saved = this.changed;
    this.failures = 0;
    this.since = 0;
  }
}

/** Saves a file by itself while it's open, and at once when the app goes to the back: a phone
 * may not come back to it. */
export function useKeeper(
  save: (last: boolean) => Promise<boolean>,
  on: boolean,
) {
  const [state, setState] = useState<Keeping>("");
  const latest = useRef(save);
  useLayoutEffect(() => {
    latest.current = save;
  });
  const keeper = useMemo(
    () => new Keeper((last) => latest.current(last), setState),
    [],
  );
  useEffect(() => {
    if (!on) return;
    const now = () => void keeper.flush();
    const hidden = () => {
      if (document.visibilityState === "hidden") now();
    };
    document.addEventListener("visibilitychange", hidden);
    addEventListener("pagehide", now);
    addEventListener("online", now);
    return () => {
      document.removeEventListener("visibilitychange", hidden);
      removeEventListener("pagehide", now);
      removeEventListener("online", now);
      keeper.forget();
    };
  }, [keeper, on]);
  return { keeper, state };
}
