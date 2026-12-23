/** When someone begins to talk, and when they're done: worked out from how loud the
 * microphone is and whether there's a voice in it. No sound is kept here, and nothing of the
 * page is needed, so it can be tried with invented sounds (turns.test.ts). */

/** What the microphone heard in a fiftieth of a second. */
export type Heard = {
  /** How loud it was, from 0 to 1. */
  level: number;
  /** Whether it hums the way a voice does: a click, a cough or a door doesn't. */
  voiced: boolean;
  /** How loud Aether's own voice is just then, from 0 to 1. */
  own: number;
};
export type Turn =
  /** Someone talks. `soft` while Aether speaks: it may only be a "mhm". */
  | { kind: "begin"; soft: boolean }
  /** They mean it: they go on talking over Aether's voice. */
  | { kind: "firm" }
  /** A short silence: time to look at what was said so far. */
  | { kind: "quiet" }
  /** They weren't done after all. */
  | { kind: "again" }
  /** They're done. */
  | { kind: "end" }
  /** It was nothing: a cough, a chair. Or, `soft`, a short word over Aether's voice, which
   * may still be "stop". */
  | { kind: "nothing"; soft: boolean };

export const STEP = 20; // Milliseconds of sound in one `Heard`.
const LOWEST = 0.01; // Below this nobody is talking to a phone.
const OVER = 3; // How far above the room's own noise a voice is.
const STILL = 1.8; // And how far above it a voice may fall between two words.
const BEGINS = 140; // Milliseconds of sound that make a beginning,
const HUMS = 60; // of which this much has to be a voice.
const FIRM = 320; // Of a voice over Aether's own before it's quiet.
const WORD = 360; // Of silence after a short word over Aether's voice.
export const LOOK = 260; // Of silence before what was said is looked at.
export const ASKED = 500; // Of silence after a question,
export const DONE = 700; // after a sentence that's finished,
export const PATIENT = 1_600; // and after one that isn't: "I was thinking that…"
const LEAST = 100; // Of a voice; less was nothing.
export const LONGEST = 90_000; // A turn; what's said by then is answered.

export type Finished = boolean | "asked";

export class Turns {
  private noise = 0.004;
  /** How much of Aether's own voice comes back in through the microphone. */
  private echo = 0.02;
  private loud: boolean[] = [];
  private hums: boolean[] = [];
  private talking = false;
  private soft = false;
  private silence = 0;
  private voice = 0;
  private length = 0;
  private looked = false;
  private limit = DONE;
  /** How long they had been silent when their turn was over, in milliseconds. */
  rested = 0;

  /** How loud the room is, and how much of Aether's voice comes back, from 0 to 1. */
  get room() {
    return { noise: this.noise, echo: this.echo };
  }
  /** They talk just now, or haven't been silent long enough. */
  get open() {
    return this.talking;
  }
  /** Whether what was said so far sounds finished; a question waits for its answer. */
  finished(how: Finished) {
    this.limit = how === "asked" ? ASKED : how ? DONE : PATIENT;
  }
  /** Forget what was going on, not what the room sounds like. */
  reset() {
    this.talking = this.soft = this.looked = false;
    this.silence = this.voice = this.length = 0;
    this.loud = [];
    this.hums = [];
    this.limit = DONE;
  }

  feed({ level, voiced, own }: Heard): Turn | null {
    const returns = own > 0.01 ? this.echo * own : 0;
    const floor = Math.max(this.noise, returns);
    const starts = Math.max(LOWEST, floor * OVER, returns ? 0.03 : 0);
    const holds = Math.max(LOWEST * 0.7, floor * STILL);
    const above = level > (this.talking ? holds : starts);
    if (!this.talking) {
      // The room is learnt quickly when it gets quieter, and slowly when it gets louder.
      if (own <= 0.01)
        this.noise += (level - this.noise) * (level < this.noise ? 0.2 : 0.004);
      else if (level < starts)
        this.echo +=
          (level / own - this.echo) * (level / own > this.echo ? 0.12 : 0.01);
      this.noise = Math.min(this.noise, 0.05);
      this.echo = Math.min(Math.max(this.echo, 0.005), 0.8);
      this.loud = [...this.loud.slice(-9), above];
      this.hums = [...this.hums.slice(-9), above && voiced];
      const count = (list: boolean[]) => list.filter(Boolean).length * STEP;
      if (count(this.loud) < BEGINS || count(this.hums) < HUMS) return null;
      this.talking = true;
      this.soft = own > 0.01;
      this.silence = 0;
      this.voice = count(this.hums);
      this.length = count(this.loud);
      this.looked = false;
      this.limit = DONE;
      return { kind: "begin", soft: this.soft };
    }
    this.length += STEP;
    if (above) {
      if (voiced) this.voice += STEP;
      const was = this.looked;
      this.silence = 0;
      this.looked = false;
      if (this.soft && this.voice >= FIRM) {
        this.soft = false;
        return { kind: "firm" };
      }
      if (was) return { kind: "again" };
      if (this.length >= LONGEST) return this.over();
      return null;
    }
    this.silence += STEP;
    // Over Aether's voice a word like "mhm" is no turn: it goes on.
    if (this.soft) return this.silence >= WORD ? this.over("nothing") : null;
    if (!this.looked && this.silence >= LOOK) {
      if (this.voice < LEAST) return this.over("nothing");
      this.looked = true;
      return { kind: "quiet" };
    }
    return this.silence >= this.limit ? this.over() : null;
  }

  private over(kind: "end" | "nothing" = "end"): Turn {
    const soft = this.soft;
    this.rested = this.silence;
    this.reset();
    return kind === "end" ? { kind } : { kind, soft };
  }
}

const HANGS =
  /(?:^|\s)(?:and|or|but|so|because|cause|if|when|while|that|which|who|the|a|an|my|your|to|of|for|with|in|on|at|from|about|like|um+|uh+|er+|hmm+|well|i|is|are|was|were|it's|i'm)[\s.,…-]*$/i;

/** Whether what was said sounds like all of it. "I was thinking about" doesn't. */
export function soundsFinished(text: string): Finished {
  const said = text.trim();
  if (!said) return false;
  if (/(?:…|\.\.\.|[,;:-])$/.test(said)) return false;
  if (/\?["'”’)]*$/.test(said)) return "asked";
  return !HANGS.test(said);
}

const plain = (text: string) =>
  text
    .toLowerCase()
    .replace(/’/g, "'")
    .replace(/[^a-z' ]+/g, " ")
    .replace(/\s+/g, " ")
    .trim();

/** What a short word over Aether's voice means: go on, be quiet, or neither. */
export function aside(text: string): "go on" | "quiet" | null {
  const said = plain(text);
  if (
    /^(?:(?:yeah|yes|yep|yup|ok|okay|right|sure|mm|mhm|mm hmm|uh huh|uhhuh|aha|ah|oh|i see|got it|great|cool|nice|exactly|true|wow)(?: |$)){1,3}$/.test(
      said,
    )
  )
    return "go on";
  if (
    /^(?:(?:ok|okay|please|hey|no)? ?)(?:stop|stop it|stop talking|wait|wait a (?:second|minute|moment)|hold on|hang on|pause|quiet|be quiet|shh+|enough|that's enough|never ?mind)(?: please| now)?$/.test(
      said,
    )
  )
    return "quiet";
  return null;
}

const BYE =
  "bye(?: bye)?|goodbye|good bye|good ?night|see you(?: later| soon| tomorrow| around)?|" +
  "talk (?:to you )?(?:later|soon|tomorrow)|catch you later|" +
  "end (?:the |this |our )?(?:call|conversation|chat|talk)|hang up|" +
  "that's all(?: for (?:now|today))?|that is all(?: for (?:now|today))?|that'll be all";
const POLITE =
  "ok|okay|alright|all right|well|great|good|cool|perfect|nice|awesome|right|so|then|now|and|" +
  "yes|yeah|no|for now|for today|aether|thanks(?: a lot| so much| again)?|" +
  "thank you(?: very much| so much| again)?|for your help|for the help|" +
  "i have to go|i've got to go|i gotta go|gotta go|i'm done|we're done|" +
  "have a (?:good|nice|great) (?:one|day|night|evening|weekend)|you too|take care|that's it";
const LEAVING = new RegExp(`^(?:(?:${BYE}|${POLITE})(?: |$))+$`);
const SAID_BYE = new RegExp(`(?:^| )(?:${BYE})(?: |$)`);

/** Whether they're saying goodbye, and nothing else: "Okay, thanks, bye!" ends the talk,
 * "How do you say goodbye in Danish?" doesn't. */
export function goodbye(text: string) {
  const said = plain(text);
  return !text.includes("?") && SAID_BYE.test(said) && LEAVING.test(said);
}
