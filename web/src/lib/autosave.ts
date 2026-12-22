export type SaveState = "idle" | "waiting" | "saving" | "saved" | "failed";

/** Saves the newest value as it changes: one save at a time, and anything that changed
 * meanwhile goes in the next one. `write` answers false (or throws) when it didn't take;
 * the value is then kept until the next change or `flush`. */
export class Autosaver<T> {
  private next: { value: T } | undefined;
  private timer: ReturnType<typeof setTimeout> | undefined;
  private running: Promise<void> | undefined;

  constructor(
    private write: (value: T) => Promise<boolean>,
    private report: (state: SaveState) => void = () => {},
  ) {}

  /** Anything not saved yet: waiting, or being saved now. */
  get pending() {
    return !!this.next || !!this.running;
  }

  /** `delay` waits for typing to settle; null waits for `flush` (the field losing focus). */
  push(value: T, delay: number | null = 0) {
    this.next = { value };
    clearTimeout(this.timer);
    if (delay === 0) void this.flush();
    else {
      this.report("waiting");
      if (delay !== null)
        this.timer = setTimeout(() => void this.flush(), delay);
    }
  }

  /** Drops a value that hasn't started saving (it became invalid, or was undone). */
  drop() {
    clearTimeout(this.timer);
    this.next = undefined;
  }

  flush(): Promise<void> {
    clearTimeout(this.timer);
    this.running ??= this.run().finally(() => {
      this.running = undefined;
    });
    return this.running;
  }

  private async run() {
    // Lets `running` be set before the first save reports back.
    await Promise.resolve();
    while (this.next) {
      const { value } = this.next;
      this.next = undefined;
      this.report("saving");
      const ok = await this.write(value).catch(() => false);
      if (this.next) continue;
      if (!ok) this.next = undefined;
      this.report(ok ? "saved" : "failed");
      if (!ok) return;
    }
  }
}
