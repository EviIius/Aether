/** Aether's voice in a conversation (SPEC §F26): lines of an answer as sound, one after the
 * other, each begun while it's still being made. It knows what has been heard so far, for the
 * captions and for when he breaks in. */

const RATE = 24_000;
const STEP = 0.02; // Seconds that one loudness stands for.
const KEPT = 6_000; // Loudnesses: two minutes.
const START = 0.2; // Seconds of a line that are there before it begins.
// And how much longer it waits while the rest of it is still made. The Mac makes sound twice as
// fast as it's heard, so this is for the way here. In his first four talks none came too late
// with 0.15.
const LEAD = 0.09;
const MORE = 0.15; // Each time some did.
const EDGE = 960; // Samples kept around what can be heard: a soft "f" is hardly there.
const SOFT = 0.008; // Quieter than this is a pause.
const PACE = 1 / 15; // Seconds a character takes, until the voice is known.

export type Line = {
  text: string;
  /** Milliseconds of quiet after it. */
  rest: number;
  /** Not the answer's own words. */
  aside?: boolean;
  /** What it stands for in the captions. */
  tag: number;
};
type Live = Line & {
  /** Sound that isn't on its way to the speaker yet; a number is that many quiet samples. */
  waiting: (Float32Array<ArrayBuffer> | number)[];
  ready: number;
  odd: Uint8Array | null;
  begun: boolean;
  pause: number;
  whole: boolean;
  done: boolean;
  /** Its first sample and how many there are, counted in the speaker's time. */
  from: number | null;
  length: number;
};

export class Mouth {
  /** Everything there was to say has been said. */
  onQuiet: () => void = () => {};
  /** A line is heard from now on. */
  onLine: (line: Line) => void = () => {};
  private context: AudioContext | null = null;
  private out: GainNode | null = null;
  private lines: Live[] = [];
  private sources = new Set<AudioBufferSourceNode>();
  /** The sample after the last one that's on its way. */
  private until = 0;
  private held = false;
  private ducked = false;
  /** It grows when a line's sound didn't come in time. */
  private lead = LEAD;
  /** How often that was. */
  late = 0;
  private pace = PACE;
  private levels = new Float32Array(KEPT);
  private stamps = new Int32Array(KEPT).fill(-1);

  /** In the tap itself: only there may a page start a sound. */
  open() {
    if (!this.context) {
      const Context =
        window.AudioContext ??
        (window as unknown as { webkitAudioContext: typeof AudioContext })
          .webkitAudioContext;
      try {
        this.context = new Context({
          sampleRate: RATE,
          latencyHint: "interactive",
        });
      } catch {
        this.context = new Context();
      }
      this.fresh();
    }
    void this.context.resume().catch(() => {});
  }
  async close() {
    this.stop();
    const context = this.context;
    this.context = this.out = null;
    await context?.close().catch(() => {});
  }
  /** After a call, or when the phone was locked, sound has to be let in again. */
  async wake() {
    if (this.context && this.context.state !== "running")
      await this.context.resume().catch(() => {});
    return this.context?.state === "running";
  }

  private fresh() {
    this.out = this.context!.createGain();
    this.out.connect(this.context!.destination);
    this.ducked = false;
  }
  private get now() {
    return this.context ? this.context.currentTime : 0;
  }
  /** What reaches his ears just now was sent a moment ago. */
  private get heardNow() {
    return Math.max(0, this.now - (this.context?.outputLatency || 0));
  }

  // --------------------------------------------------------------- what's to be said

  /** A line that's going to be said, after the ones before it. */
  add(line: Line) {
    const live: Live = {
      ...line,
      waiting: [],
      ready: 0,
      odd: null,
      begun: false,
      pause: 0,
      whole: false,
      done: false,
      from: null,
      length: 0,
    };
    this.lines.push(live);
    return {
      /** With its `last` part it's here as a whole, and begins without a reserve. */
      push: (bytes: Uint8Array, last = false) => {
        live.whole ||= last;
        this.push(live, bytes);
        if (last) this.flow();
      },
      end: () => {
        if (live.whole) return;
        live.whole = true;
        this.flow();
      },
    };
  }

  /** Its sound, 16 bits a sample, as it comes in. */
  private push(line: Live, bytes: Uint8Array) {
    if (!this.lines.includes(line) || !bytes.length) return;
    let all = bytes;
    if (line.odd) {
      all = new Uint8Array(line.odd.length + bytes.length);
      all.set(line.odd);
      all.set(bytes, line.odd.length);
      line.odd = null;
    }
    if (all.length % 2) {
      line.odd = all.slice(-1);
      all = all.subarray(0, all.length - 1);
    }
    const count = all.length / 2;
    const view = new DataView(all.buffer, all.byteOffset, all.byteLength);
    const sound = new Float32Array(count);
    let first = -1;
    let last = -1;
    for (let i = 0; i < count; i++) {
      const sample = view.getInt16(2 * i, true) / 32_768;
      sound[i] = sample;
      if (Math.abs(sample) > SOFT) {
        if (first < 0) first = i;
        last = i;
      }
    }
    // The quiet before it isn't waited for, and the quiet after it is `rest`.
    if (last < 0) {
      if (line.begun) line.pause += count;
      return;
    }
    const from = line.begun ? 0 : Math.max(0, first - EDGE);
    const to = Math.min(count, last + EDGE);
    if (line.pause) {
      line.waiting.push(line.pause);
      line.pause = 0;
    }
    line.begun = true;
    line.waiting.push(sound.slice(from, to));
    line.ready += to - from;
    line.pause = count - to;
    this.flow();
  }

  /** He talks: nothing begins until it's clear what he wants. */
  hold(on: boolean) {
    this.held = on;
    if (!on) this.flow();
  }

  /** Sends what's there on its way, line by line. */
  private flow() {
    const context = this.context;
    if (!context || !this.out) return;
    const frame = (seconds: number) => Math.ceil(seconds * RATE);
    for (const [index, line] of this.lines.entries()) {
      if (line.done) continue;
      if (line.from === null) {
        if (this.held) return;
        if (!line.whole && line.ready < START * RATE) return;
        if (line.ready) {
          const before = this.lines[index - 1];
          line.from = Math.max(
            frame(this.now + (line.whole ? 0.03 : this.lead)),
            this.until + frame((before?.rest ?? 0) / 1000),
          );
          this.until = line.from;
          this.tell(line);
        }
      }
      for (const part of line.waiting) {
        if (typeof part === "number") {
          this.until += part;
          continue;
        }
        // It wasn't made in time: a short breath rather than a stutter.
        const soon = frame(this.now + 0.01);
        if (this.until < soon) {
          this.late++;
          this.lead = Math.min(0.6, this.lead + MORE);
          this.until = soon + frame(0.08);
        }
        const buffer = context.createBuffer(1, part.length, RATE);
        buffer.copyToChannel(part, 0);
        const source = context.createBufferSource();
        source.buffer = buffer;
        source.connect(this.out);
        source.start(this.until / RATE);
        this.sources.add(source);
        source.onended = () => {
          this.sources.delete(source);
          source.disconnect();
          this.rest();
        };
        this.note(this.until, part);
        this.until += part.length;
      }
      line.waiting = [];
      if (line.from !== null) line.length = this.until - line.from;
      if (!line.whole) return;
      line.done = true;
      if (line.length && line.text.length > 30) {
        const took = line.length / RATE / line.text.length;
        this.pace += (took - this.pace) * 0.4;
      }
    }
    this.rest();
  }

  private tell(line: Live) {
    const wait = Math.max(0, line.from! / RATE - this.heardNow);
    setTimeout(() => {
      if (this.lines.includes(line)) this.onLine(line);
    }, wait * 1000);
  }

  private resting = false;
  /** Says so once when all of it has been heard. */
  private rest() {
    if (this.resting || !this.lines.length) return;
    this.resting = true;
    queueMicrotask(() => {
      this.resting = false;
      if (!this.busy) this.onQuiet();
    });
  }

  /** Something is being said, or about to be. */
  get busy() {
    return this.sources.size > 0 || this.lines.some((line) => !line.done);
  }
  /** A line can be heard. */
  get speaking() {
    return this.sources.size > 0;
  }
  /** Lines whose sound isn't all here yet. */
  get coming() {
    return this.lines.filter((line) => !line.whole).length;
  }
  /** Seconds of sound that are on their way to the speaker. */
  get ahead() {
    return Math.max(0, this.until / RATE - this.now);
  }

  // --------------------------------------------------------------- quieter, and quiet

  /** Softly, while it isn't clear yet whether he means to break in. */
  duck(on: boolean) {
    if (!this.out || this.ducked === on) return;
    this.ducked = on;
    this.out.gain.setTargetAtTime(on ? 0.2 : 1, this.now, on ? 0.03 : 0.09);
  }

  /** Quiet, now. What he has heard of the answer by then. */
  stop(): string {
    const heard = this.heard();
    const { context, out } = this;
    if (context && out) {
      const end = context.currentTime + 0.07;
      out.gain.cancelScheduledValues(context.currentTime);
      out.gain.setTargetAtTime(0, context.currentTime, 0.015);
      for (const source of this.sources) {
        source.onended = null;
        try {
          source.stop(end);
        } catch {
          // It hadn't begun.
        }
      }
      setTimeout(() => out.disconnect(), 200);
      const now = Math.floor(this.now / STEP);
      for (let i = 0; i < KEPT; i++)
        if (this.stamps[i]! > now) this.stamps[i] = -1;
      this.fresh();
      this.until = Math.ceil(end * RATE);
    }
    this.sources.clear();
    this.lines = [];
    this.held = false;
    return heard;
  }

  /** The words of the answer that were said by now. */
  heard() {
    const at = this.heardNow * RATE;
    return this.lines
      .filter((line) => !line.aside && line.from !== null && line.from < at)
      .map((line) => {
        const share = this.share(line, at);
        if (share >= 1) return line.text;
        const upTo = line.text.slice(0, Math.round(line.text.length * share));
        return upTo.slice(0, upTo.lastIndexOf(" ") + 1);
      })
      .join(" ")
      .trim();
  }

  private share(line: Live, at: number) {
    const guess = line.text.length * this.pace * RATE;
    const length = line.whole
      ? line.length
      : Math.max(guess, line.length + 0.3 * RATE);
    return Math.min(1, Math.max(0, (at - line.from!) / Math.max(1, length)));
  }
  /** The line that's heard just now, and how much of it, from 0 to 1. */
  place(): { tag: number; share: number } | null {
    const at = this.heardNow * RATE;
    const line = this.lines
      .filter((one) => one.from !== null && one.from <= at)
      .at(-1);
    return line ? { tag: line.tag, share: this.share(line, at) } : null;
  }

  // --------------------------------------------------------------- how loud it is

  private note(from: number, sound: Float32Array) {
    const size = STEP * RATE;
    for (let start = 0; start < sound.length; start += size) {
      let sum = 0;
      const end = Math.min(sound.length, start + size);
      for (let i = start; i < end; i++) sum += sound[i]! ** 2;
      const bin = Math.floor((from + start) / size);
      this.levels[bin % KEPT] = Math.sqrt(sum / Math.max(1, end - start));
      this.stamps[bin % KEPT] = bin;
    }
  }
  private at(bin: number) {
    const place = bin % KEPT;
    return bin >= 0 && this.stamps[place] === bin ? this.levels[place]! : 0;
  }
  /** How loud it's heard now, from 0 to 1. */
  level() {
    return this.at(Math.floor(this.heardNow / STEP)) * (this.ducked ? 0.2 : 1);
  }
  /** The loudest it has been in the last third of a second: what may still come back in
   * through the microphone. */
  own() {
    if (!this.sources.size && this.ahead <= 0 && !this.lines.length) return 0;
    const now = Math.floor(this.now / STEP);
    let most = 0;
    for (let bin = now - 16; bin <= now + 1; bin++)
      most = Math.max(most, this.at(bin));
    return most * (this.ducked ? 0.35 : 1);
  }

  // --------------------------------------------------------------- small sounds

  /** Two soft notes: up when Aether listens, down when the talk is over. */
  chime(up: boolean) {
    const context = this.context;
    if (!context) return;
    const notes = up ? [523.25, 783.99] : [659.25, 440];
    notes.forEach((pitch, n) => {
      const at = context.currentTime + 0.02 + n * 0.11;
      const tone = context.createOscillator();
      const loud = context.createGain();
      tone.frequency.value = pitch;
      loud.gain.setValueAtTime(0, at);
      loud.gain.linearRampToValueAtTime(0.055, at + 0.012);
      loud.gain.exponentialRampToValueAtTime(0.0004, at + 0.34);
      tone.connect(loud).connect(context.destination);
      tone.start(at);
      tone.stop(at + 0.36);
    });
  }
}
