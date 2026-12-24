import { ApiError } from "@/lib/api";
import type { components } from "@/lib/api-types";

/** What he's saying. It goes to the Mac in parts while he still talks (server: speech/clips.py),
 * so that when he stops only the last bit is on its way. */

const PART = 25; // Pieces of sound that go in one: half a second.

export function together(pieces: Int16Array[]) {
  const all = new Int16Array(pieces.reduce((sum, one) => sum + one.length, 0));
  let at = 0;
  for (const one of pieces) {
    all.set(one, at);
    at += one.length;
  }
  return all;
}

const send = (path: string, sound: Int16Array) =>
  fetch(`/api/speech/hear${path}`, {
    method: "POST",
    headers: { "Content-Type": "application/octet-stream" },
    body: sound.buffer as ArrayBuffer,
  });

export class Clip {
  private readonly name = crypto.randomUUID().replaceAll("-", "");
  private readonly pieces: Int16Array[];
  /** How many of them are at the Mac, or on their way there, and their size in bytes. */
  private gone = 0;
  private bytes = 0;

  constructor(
    before: Int16Array[],
    /** The Mac takes parts; otherwise all of it goes at the end. */
    private parts: boolean,
  ) {
    this.pieces = [...before];
  }

  add(piece: Int16Array) {
    this.pieces.push(piece);
    if (!this.parts || this.pieces.length - this.gone < PART) return;
    const part = together(this.pieces.slice(this.gone));
    const start = this.bytes;
    this.gone = this.pieces.length;
    this.bytes += part.byteLength;
    send(`/${this.name}?start=${start}`, part).then(
      (response) => {
        if (!response.ok) this.parts = false;
      },
      () => (this.parts = false),
    );
  }

  all() {
    return together(this.pieces);
  }

  /** What he has said so far, written down by the Mac's quick listener. */
  async words(chat?: string): Promise<string> {
    const query = new URLSearchParams(chat ? { chat } : {});
    const whole = () => send(`?${query}`, this.all());
    let response: Response;
    if (this.parts && this.gone) {
      const rest = together(this.pieces.slice(this.gone));
      const more = new URLSearchParams(query);
      more.set("clip", this.name);
      more.set("start", String(this.bytes));
      response = await send(`?${more}`, rest);
      // A part got lost on the way.
      if (response.status === 409) response = await whole();
    } else response = await whole();
    const data = await response.json().catch(() => null);
    if (!response.ok)
      throw new ApiError(
        data?.error?.code ?? "speech_failed",
        data?.error?.message ?? "",
      );
    return (data as components["schemas"]["SpeechHeard"]).text.trim();
  }
}
