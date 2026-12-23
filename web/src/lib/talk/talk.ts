import { useEffect } from "react";
import { create } from "zustand";
import { api, ApiError } from "@/lib/api";
import type { components } from "@/lib/api-types";
import { givesWay, micProblem, transcribeClip } from "@/lib/dictation";
import { stuckModel } from "@/lib/errors";
import { markUnfinished } from "@/lib/pwa";
import { speech, useSpeech } from "@/lib/speech/player";
import { workingPhase } from "@/lib/status-words";
import { useRuns } from "@/stores/runs";
import { canHear, Mic, type Piece } from "./mic";
import { Mouth, type Line } from "./mouth";
import { aside, goodbye, soundsFinished, Turns } from "./turns";
import { next, Written, type Sentence } from "./written";

/** Talking with the model (SPEC §F26): he talks, his words go into the chat as a message, and
 * the answer is said while it's written. The microphone is only on while a conversation is,
 * its sound goes to this Mac and is kept nowhere, and all that was said is in the chat. */

export type Phase =
  | "off"
  /** The microphone is on its way. */
  | "starting"
  | "listening"
  /** He talks. */
  | "hearing"
  /** What he said is written down, or answered. */
  | "thinking"
  | "speaking"
  /** Nobody said a word for a while: the microphone is off until he taps. */
  | "asleep"
  | "failed";

type State = {
  phase: Phase;
  /** Over the whole screen, or a bar over the message box. */
  large: boolean;
  muted: boolean;
  /** The chat it's in; none until its first message. */
  chat?: string;
  /** What he said last, and what's said to it. */
  said: string;
  told: Sentence[];
  /** What the model is doing before it answers: "Searching the web". */
  working: string;
  problem: string;
};
export const useTalk = create<State>(() => ({
  phase: "off",
  large: false,
  muted: false,
  said: "",
  told: [],
  working: "",
  problem: "",
}));
const set = useTalk.setState;
const get = useTalk.getState;

/** What the page gives a conversation: how a message is sent, and when one can be. */
export type Door = {
  chat?: string;
  /** Nothing is being answered or loaded. */
  free: boolean;
  /** Its answer's run gets the name `run`. Returns the chat, or nothing when it failed. */
  send: (text: string, run: string, heard?: string) => Promise<string | null>;
  /** The model reads the chat while he talks, so that only his words are left. */
  ahead: () => void;
};
let door: Door | null = null;

type Answer = {
  run: string;
  /** Its words as they're written, and the sound of its first sentence, straight from the
   * Mac (server: speech/live.py). Null once that's over, or when it failed. */
  live: EventSource | null;
  /** All that has come that way, until it failed: then the chat's own words count. */
  text: string | null;
  opening?: Opening;
  written: Written;
  /** How many of its sentences the voice was given. */
  asked: number;
  done: boolean;
  /** The voice failed: the rest is only shown. */
  silent: boolean;
  stop: AbortController;
  off: () => void;
  timers: ReturnType<typeof setTimeout>[];
};

/** The first sentence, which the Mac says without being asked. */
type Opening = {
  text: string;
  /** What has come of its sound before it was wanted, each with whether it's the last. */
  parts: [Uint8Array, boolean][];
  sound?: ReturnType<Mouth["add"]>;
  /** It's all here; or the voice failed. */
  end?: "whole" | "failed";
};

const BEFORE = 20; // Pieces of sound kept from before he was heard: 0.4 seconds.
const SLEEPS = 3 * 60_000; // Without a word.
const SLEEPS_MUTED = 15 * 60_000;
const LOOKS_UP = [
  "Let me look that up.",
  "Let me check.",
  "One moment, I'm looking.",
];

const mouth = new Mouth();
const turns = new Turns();
let mic: Mic | null = null;
/** Which conversation this is: what an earlier one still waits for is dropped. */
let round = 0;
let before: Int16Array[] = [];
let clip: Int16Array[] | null = null;
/** What he has said so far, asked for at every short silence. */
let looked: Promise<string> | null = null;
let looks = 0;
/** Words that were written down when he went on talking. */
let pending = "";
let answer: Answer | null = null;
/** Where the line of the voice that begins with a sentence ends. */
let lines = new Map<number, number>();
/** The last he heard of an answer he broke into. */
let cutOff: string | undefined;
let sending = false;
let leaving = false;
let latest = 0; // When something was last said.
let loud = 0; // The microphone, for the ring.
let deaf = 0; // Until when it only hears its own small sound.
let awake: { release(): Promise<void> } | null = null;

type Turn = Partial<components["schemas"]["TalkTurn"]>;
/** How it goes, in numbers only (server: GET /api/speech/talks): what was said isn't in it. */
type Numbers = Required<
  Pick<
    components["schemas"]["TalkNumbers"],
    "soft" | "nods" | "echoes" | "nothing"
  >
> & { began: number; turns: Turn[] };
const fresh = (): Numbers => ({
  began: performance.now(),
  turns: [],
  soft: 0,
  nods: 0,
  echoes: 0,
  nothing: 0,
});
let numbers = fresh();
/** His last word, and what has happened since: until the answer's first word is heard. */
let since: { spoke: number; turn: Turn } | null = null;
/** How long after his last word something happened, the first time it does. */
const mark = (step: "sent" | "word" | "line") => {
  if (since && !since.turn[step])
    since.turn[step] = Math.round(now() - since.spoke);
};

const on = () => !["off", "failed", "asleep"].includes(get().phase);
const now = () => performance.now();
const reason = (error: unknown, otherwise: string) =>
  error instanceof ApiError && error.message ? error.message : otherwise;

// ------------------------------------------------------------------ what the Mac hears

function together(pieces: Int16Array[]) {
  const all = new Int16Array(pieces.reduce((sum, one) => sum + one.length, 0));
  let at = 0;
  for (const one of pieces) {
    all.set(one, at);
    at += one.length;
  }
  return all;
}

/** A clip as a file, for the Mac's transcription when there's no quicker listener. */
function asFile(sound: Int16Array) {
  const head = new DataView(new ArrayBuffer(44));
  const word = (at: number, text: string) =>
    [...text].forEach((c, i) => head.setUint8(at + i, c.charCodeAt(0)));
  const size = sound.length * 2;
  word(0, "RIFF");
  head.setUint32(4, 36 + size, true);
  word(8, "WAVEfmt ");
  head.setUint32(16, 16, true);
  head.setUint16(20, 1, true);
  head.setUint16(22, 1, true);
  head.setUint32(24, 16_000, true);
  head.setUint32(28, 32_000, true);
  head.setUint16(32, 2, true);
  head.setUint16(34, 16, true);
  word(36, "data");
  head.setUint32(40, size, true);
  return new Blob([head.buffer, sound.buffer as ArrayBuffer], {
    type: "audio/wav",
  });
}

async function hear(pieces: Int16Array[]): Promise<string> {
  const sound = together(pieces);
  if (!useSpeech.getState().voices?.hears)
    return transcribeClip(asFile(sound), ".wav");
  const chat = get().chat;
  const response = await fetch(
    `/api/speech/hear${chat ? `?chat=${encodeURIComponent(chat)}` : ""}`,
    {
      method: "POST",
      headers: { "Content-Type": "application/octet-stream" },
      body: sound.buffer as ArrayBuffer,
    },
  );
  const data = await response.json().catch(() => null);
  if (!response.ok)
    throw new ApiError(
      data?.error?.code ?? "speech_failed",
      data?.error?.message ?? "",
    );
  return (data as components["schemas"]["SpeechHeard"]).text.trim();
}

/** Every fiftieth of a second. */
function piece({ pcm, level, voiced }: Piece) {
  if (!on() || get().phase === "starting") return;
  loud = get().muted ? 0 : level;
  if (get().muted) {
    if (get().phase === "listening" && now() - latest > SLEEPS_MUTED) sleep();
    return;
  }
  if (now() < deaf) return;
  before.push(pcm);
  if (before.length > BEFORE) before.shift();
  clip?.push(pcm);
  const turn = turns.feed({ level, voiced, own: mouth.own() });
  switch (turn?.kind) {
    case "begin":
      clip = [...before];
      looked = null;
      if (turn.soft) {
        numbers.soft++;
        mouth.duck(true);
      } else {
        mouth.hold(true);
        set({ phase: "hearing", problem: "" });
        if (!answer) door?.ahead();
      }
      break;
    case "firm":
      breakIn();
      mouth.hold(true);
      set({ phase: "hearing", problem: "" });
      door?.ahead();
      break;
    case "quiet":
      look();
      break;
    case "again":
      looked = null;
      looks++;
      break;
    case "end":
      void over();
      break;
    case "nothing": {
      const was = clip;
      clip = null;
      if (turn.soft && was) void nod(was);
      else {
        numbers.nothing++;
        mouth.hold(false);
        settle();
      }
      break;
    }
    default:
      if (get().phase === "listening" && now() - latest > SLEEPS) sleep();
  }
}

/** A short silence: what was said so far is written down, which also tells whether it's all. */
function look() {
  if (!clip) return;
  const mine = ++looks;
  const asked = (looked = hear([...clip]));
  asked.then(
    (text) => {
      if (mine === looks && turns.open) turns.finished(soundsFinished(text));
    },
    () => {},
  );
}

/** He's done. */
async function over() {
  const mine = round;
  const spoke = now() - turns.rested;
  const asked = looked ?? hear(clip ?? []);
  clip = looked = null;
  looks++;
  set({ phase: "thinking", working: "" });
  let said = "";
  try {
    said = await asked;
  } catch (error) {
    if (mine !== round) return;
    set({ problem: reason(error, "Your Mac didn't catch that. Try again.") });
  }
  if (mine !== round) return;
  if (/[\p{L}\p{N}]/u.test(said)) pending = `${pending} ${said}`.trim();
  // He went on: this belongs to what he's saying now.
  if (turns.open) return;
  if (pending) {
    const written = Math.round(now() - spoke);
    since = { spoke, turn: { written, broke_in: !!cutOff } };
    return respond(pending);
  }
  mouth.hold(false);
  settle();
}

const words = (text: string) =>
  text
    .toLowerCase()
    .replace(/[^\p{L}\p{N}' ]+/gu, " ")
    .split(/\s+/)
    .filter(Boolean);
const OWN = /^(?:why|what|no|how|when|who|where|which|stop|wait)$/;

/** Aether's own words, come back in through the microphone. */
function echoes(text: string) {
  const said = words(text);
  if (said.length === 1 && OWN.test(said[0]!)) return false;
  const told = new Set(
    words(
      get()
        .told.map((one) => one.text)
        .join(" "),
    ),
  );
  const known = said.filter((word) => told.has(word)).length;
  return known >= 0.75 * said.length;
}

/** A short word over Aether's voice: "mhm" lets it go on, "stop" doesn't. */
async function nod(pieces: Int16Array[]) {
  const mine = round;
  const said = await hear(pieces).catch(() => "");
  if (mine !== round || turns.open) return;
  const meant = aside(said);
  const itself = !meant && !!said && echoes(said);
  if (!mouth.busy || !said || meant === "go on" || itself) {
    if (itself) numbers.echoes++;
    else numbers.nods++;
    mouth.duck(false);
    return;
  }
  breakIn();
  if (meant === "quiet") settle();
  else void respond(said);
}

// ------------------------------------------------------------------ the answer

/** Quiet at once, and remembers how far he heard it. */
function breakIn() {
  const heard = mouth.stop();
  if (!answer) return;
  const all = answer.written.sentences
    .filter((one) => !one.aside)
    .map((one) => one.text)
    .join(" ");
  const whole = answer.done && heard.length >= 0.93 * all.length;
  cutOff = whole || !heard ? undefined : heard.slice(-200);
  drop();
}

/** Lets go of an answer: what isn't written yet won't be. */
function drop() {
  const mine = answer;
  if (!mine) return;
  answer = null;
  mine.off();
  mine.live?.close();
  mine.stop.abort();
  mine.timers.forEach(clearTimeout);
  if (!mine.done) cancel(mine.run);
}
const cancel = (run: string) =>
  void api(`/runs/${run}/cancel`, {}).catch(() => {});

/** The chat answers one message at a time. */
async function free() {
  const from = now();
  while (door && !door.free && now() - from < 8_000)
    await new Promise((resolve) => setTimeout(resolve, 40));
}

async function respond(text: string) {
  const mine = round;
  pending = "";
  latest = now();
  if (goodbye(text)) return leave(text);
  const heard = cutOff;
  cutOff = undefined;
  mouth.stop();
  drop();
  set({
    phase: "thinking",
    said: text,
    told: [],
    working: "",
    problem: "",
  });
  await free();
  if (mine !== round) return;
  // The answer has its name before it exists: whoever listens for it and sends the message at
  // the same time waits for one way to the Mac and back, not for two.
  const run = crypto.randomUUID().replaceAll("-", "");
  sending = true;
  const waiting = follow(run);
  const chat = await (door?.send(text, run, heard) ?? null);
  sending = false;
  // He broke in before there was an answer to stop.
  if (chat && answer !== waiting && !waiting.done) cancel(run);
  if (mine !== round) return;
  if (!chat) {
    if (answer === waiting) {
      waiting.done = true; // There's nothing to stop.
      drop();
    }
    set({ problem: "That didn't reach your Mac. Say it again." });
    settle();
    return;
  }
  mark("sent");
  set({ chat });
}

const bytes = (base64: string) =>
  Uint8Array.from(atob(base64), (letter) => letter.charCodeAt(0));

/** Listens to an answer whose message may still be on its way. */
function listen(mine: Answer, read: () => void) {
  const source = new EventSource(`/api/speech/answers/${mine.run}`);
  const close = () => {
    source.close();
    if (mine.live === source) mine.live = null;
  };
  const on = <T>(kind: string, then: (data: T) => void) =>
    source.addEventListener(kind, (event) => {
      if (answer !== mine) return close();
      then(JSON.parse((event as MessageEvent<string>).data) as T);
    });
  const opens = (text?: string) => {
    if (text) mine.opening = { text, parts: [] };
  };
  on<{ text: string; says?: string }>("text", ({ text, says }) => {
    mine.text += text;
    opens(says);
    read();
  });
  on<{ says?: string; ok: boolean }>("done", ({ says, ok }) => {
    opens(says);
    if (!mine.opening || mine.opening.end) close();
    if (ok) mine.done = true;
    else mine.text = null; // Why, stands in the chat's own message.
    read();
  });
  on<{ pcm: string; last: boolean }>("sound", ({ pcm, last }) => {
    const { opening } = mine;
    if (opening?.sound) opening.sound.push(bytes(pcm), last);
    else opening?.parts.push([bytes(pcm), last]);
  });
  on<{ ok: boolean }>("said", ({ ok }) => {
    const opening = mine.opening!;
    opening.end = ok ? "whole" : "failed";
    if (mine.done) close();
    opening.sound?.end();
    if (opening.sound && !ok) voiceless(mine);
    pump();
  });
  source.onerror = () => {
    // The connection broke. The chat has one of its own, and the voice can be asked.
    if (mine.live !== source) return;
    close();
    mine.text = null;
    if (mine.opening?.sound && !mine.opening.end) {
      mine.opening.end = "whole";
      mine.opening.sound.end();
    }
    if (answer === mine) read();
  };
  return source;
}

/** The voice failed: the rest of the answer is only shown. */
function voiceless(mine: Answer) {
  mine.silent = true;
  set({ problem: "The voice stopped. The answer is on your screen." });
}

function follow(run: string) {
  const mine: Answer = {
    run,
    live: null,
    text: "",
    written: new Written(),
    asked: 0,
    done: false,
    silent: false,
    stop: new AbortController(),
    off: () => {},
    timers: [],
  };
  answer = mine;
  lines = new Map();
  let seen = false;
  const read = () => {
    if (answer !== mine) return;
    const live = useRuns.getState().runs[run];
    const count = mine.written.sentences.length;
    if (mine.text === null && live)
      mine.done = live.stage === "done" || live.message.status !== "streaming";
    const content = mine.text ?? live?.message.content;
    if (content) mark("word");
    mine.written.feed(content ?? "", mine.done);
    if (mine.written.sentences.length !== count)
      set({ told: [...mine.written.sentences] });
    if (live) {
      seen = true;
      const { message, stage, steps, position } = live;
      const doing = workingPhase(message, stage, steps, position);
      const working =
        doing && !["working", "thinking"].includes(doing.kind)
          ? doing.label
          : "";
      if (working !== get().working) set({ working });
      if (mine.done && message.status === "error" && !count) {
        const stuck = stuckModel(message);
        set({
          problem: stuck
            ? `${stuck.model_id} is stuck in Ollama. You can free it in the chat.`
            : "No answer came. Say it again.",
        });
      }
    } else if (seen) mine.done = true;
    pump();
  };
  mine.live = listen(mine, read);
  mine.off = useRuns.subscribe(read);
  // Someone who looks something up says so.
  const filler = (texts: string[], when: () => boolean) => () => {
    if (answer !== mine || mine.written.sentences.length || mouth.busy) return;
    if (when() && !turns.open)
      void speak(mine, {
        text: texts[Math.floor(Math.random() * texts.length)]!,
        rest: 200,
        aside: true,
        tag: -1,
      });
  };
  mine.timers = [
    setTimeout(
      filler(LOOKS_UP, () => !!get().working),
      1_300,
    ),
    setTimeout(
      filler(["One moment."], () => true),
      5_000,
    ),
  ];
  return mine;
}

/** Gives the voice what's ready, two lines ahead at most. */
function pump() {
  const mine = answer;
  if (!mine) return;
  const all = mine.written.sentences;
  while (mouth.coming < 2) {
    const found = next(all, mine.asked);
    if (!found) break;
    const [line, to] = found;
    const tag = mine.asked;
    mine.asked = to;
    lines.set(tag, to);
    if (mine.silent) continue;
    const { opening } = mine;
    if (!tag && opening?.text === line.text && opening.end !== "failed")
      begins(opening, { ...line, tag });
    else void speak(mine, { ...line, tag });
  }
  if (!mouth.busy) finished();
}

/** The first sentence: its sound is here already, or on its way. */
function begins(opening: Opening, line: Line) {
  mark("line");
  const sound = (opening.sound = mouth.add(line));
  for (const [pcm, last] of opening.parts) sound.push(pcm, last);
  opening.parts = [];
  if (opening.end) sound.end();
}

async function speak(mine: Answer | null, line: Line) {
  if (mine && !line.aside) mark("line");
  const sound = mouth.add(line);
  const signal = mine?.stop.signal;
  try {
    const response = await fetch("/api/speech/say", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ text: line.text, soon: line.tag <= 0 }),
      signal,
    });
    if (!response.ok) throw new Error(String(response.status));
    const reader = response.status === 204 ? null : response.body?.getReader();
    for (;;) {
      const part = await reader?.read();
      if (!part || part.done) break;
      sound.push(part.value);
    }
  } catch {
    if (!signal?.aborted && mine && answer === mine) voiceless(mine);
  } finally {
    sound.end();
    if (mine && answer === mine) pump();
  }
}

/** All of the answer was said, or there's more to come. */
function finished() {
  if (leaving) return stop(true);
  const mine = answer;
  if (mine?.done && mine.asked >= mine.written.sentences.length) {
    mine.off();
    mine.live?.close();
    mine.timers.forEach(clearTimeout);
    answer = null;
    cutOff = undefined;
    latest = now();
  }
  settle();
}

/** What's going on, when nobody has just begun or stopped. */
function settle() {
  if (!on() || get().phase === "starting") return;
  const phase =
    turns.open && clip && !mouth.busy
      ? "hearing"
      : mouth.speaking
        ? "speaking"
        : answer || sending
          ? "thinking"
          : "listening";
  if (phase !== get().phase) set({ phase });
}
mouth.onQuiet = () => {
  if (answer) pump();
  else finished();
};
mouth.onLine = (line) => {
  latest = now();
  if (since && !line.aside) {
    const { spoke, turn } = since;
    since = null;
    numbers.turns.push({ ...turn, first: Math.round(now() - spoke) });
  }
  if (on()) set({ phase: "speaking" });
};

// ------------------------------------------------------------------ beginning and ending

/** An iPhone plays and hears at once only when it's told that a page does. */
function session(type: "play-and-record" | "auto") {
  const audio = (navigator as { audioSession?: { type: string } }).audioSession;
  if (audio)
    try {
      audio.type = type;
    } catch {
      // An older iPhone: it works that out itself.
    }
}

/** The screen stays on: a phone that locks stops hearing. */
async function stayAwake() {
  try {
    const lock = (
      navigator as unknown as {
        wakeLock?: {
          request(kind: "screen"): Promise<{ release(): Promise<void> }>;
        };
      }
    ).wakeLock;
    awake ??= (await lock?.request("screen")) ?? null;
  } catch {
    awake = null;
  }
}
function letSleep() {
  void awake?.release().catch(() => {});
  awake = null;
}

const TALKED = "aether-talked"; // When he last did, on this device.
const LATELY = 14 * 24 * 60 * 60_000;
const LOADED = 20 * 60_000; // What's loaded stays for half an hour.
let loading = 0;

/** Someone who talks with Aether has opened it: what listens and what speaks take some seconds
 * to load, and a new chat's rules some to read, so that begins now, and not with his first
 * word. A chat that has begun is read when he talks: it may be long, and he may only look. */
function atHand() {
  if (document.visibilityState !== "visible" || on()) return;
  if (Date.now() - loading < LOADED) return;
  try {
    const last = Number(localStorage.getItem(TALKED));
    if (Date.now() - last > LATELY) return;
  } catch {
    return;
  }
  loading = Date.now();
  void api("/speech/wake", {}).catch(() => (loading = 0));
  if (!door?.chat) door?.ahead();
}

/** Keeps a conversation at hand while the button for it is there. */
export function useAtHand(can: boolean) {
  useEffect(() => {
    if (!can) return;
    atHand();
    document.addEventListener("visibilitychange", atHand);
    return () => document.removeEventListener("visibilitychange", atHand);
  }, [can]);
}

async function returned() {
  if (document.visibilityState !== "visible" || !on()) return;
  awake = null;
  const mine = round;
  const [hears, speaks] = await Promise.all([mic?.wake(), mouth.wake()]);
  if (mine !== round || !on()) return;
  if (hears && speaks) void stayAwake();
  else sleep();
}

/** How it went, for whoever looks into why one went badly. */
function tellNumbers() {
  const { began, ...rest } = numbers;
  if (!rest.turns.length && !rest.soft) return;
  const { noise, echo } = turns.room;
  void fetch("/api/speech/talks", {
    method: "POST",
    keepalive: true,
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      ...rest,
      turns: rest.turns.slice(-500),
      late: mouth.late,
      seconds: Math.round((now() - began) / 1000),
      noise: +noise.toFixed(4),
      echo: +echo.toFixed(3),
      voice: useSpeech.getState().voices?.voice ?? "",
      device: navigator.userAgent.slice(0, 300),
    }),
  }).catch(() => {});
}

function quietly() {
  mic?.stop();
  mic = null;
  loud = 0;
  clip = looked = null;
  before = [];
  pending = "";
  turns.reset();
}

/** What's still being written is finished in the chat, without being said. */
function leaveWriting() {
  if (answer) answer.done = true;
  drop();
  mouth.stop();
}

/** The microphone goes off; the talk is where it was. */
function sleep() {
  leaveWriting();
  quietly();
  letSleep();
  session("auto");
  set({ phase: "asleep", muted: false });
}

function fail(problem: string) {
  round++;
  leaveWriting();
  quietly();
  letSleep();
  session("auto");
  set({ phase: "failed", problem });
}

function stop(chime = false) {
  if (get().phase === "off") return;
  round++;
  leaving = false;
  leaveWriting();
  tellNumbers();
  if (chime) mouth.chime(false);
  quietly();
  letSleep();
  document.removeEventListener("visibilitychange", returned);
  markUnfinished("talk", false);
  set({
    phase: "off",
    muted: false,
    chat: undefined,
    said: "",
    told: [],
    working: "",
    problem: "",
  });
  const mineToo = round;
  setTimeout(
    () => {
      if (mineToo !== round) return;
      session("auto");
      void mouth.close();
    },
    chime ? 600 : 100,
  );
}

// One voice and one ear at a time: reading something aloud, dictating and recording a meeting
// each end the talk.
givesWay.add(() => stop());
useSpeech.subscribe((state, was) => {
  if (state.status !== was.status && state.status === "waiting") stop();
});

function leave(text: string) {
  mouth.stop();
  drop();
  leaving = true;
  const bye = "Talk to you later.";
  set({
    phase: "speaking",
    said: text,
    told: [{ text: bye, rest: 0, part: 0, aside: true }],
    working: "",
  });
  void speak(null, { text: bye, rest: 0, aside: true, tag: 0 });
}

export const talk = {
  /** Whether this browser and this Mac can hold a conversation. */
  can(transcribes: boolean) {
    const { voices } = useSpeech.getState();
    return !!voices?.ready && (!!voices.hears || transcribes) && canHear();
  },
  open(next: Door | null) {
    door = next;
  },
  /** Whether a message is on its way into its first chat. */
  get arriving() {
    return sending;
  },

  /** Begins, or goes on after a sleep. Call it in the tap itself: only there may a page start
   * a sound or ask for the microphone. */
  async start(large: boolean) {
    if (on()) return;
    const again = get().phase === "asleep" || get().phase === "failed";
    if (!again) {
      numbers = fresh();
      mouth.late = 0;
    }
    since = null;
    const mine = ++round;
    speech.stop();
    leaving = sending = false;
    session("play-and-record");
    mouth.open();
    const ears = (mic = new Mic(piece, () => {
      if (mic === ears) sleep();
    }));
    set({
      phase: "starting",
      problem: "",
      ...(again ? {} : { large, chat: door?.chat, said: "", told: [] }),
    });
    markUnfinished("talk", true);
    try {
      localStorage.setItem(TALKED, String(Date.now()));
    } catch {
      // Then it's loaded when he taps.
    }
    document.addEventListener("visibilitychange", returned);
    door?.ahead();
    const waking = api("/speech/wake", {}).then(
      () => "",
      (error: unknown) => reason(error, "Your Mac didn't answer."),
    );
    try {
      await ears.start();
    } catch (error) {
      if (mine === round) fail(micProblem(error));
      return;
    }
    const problem = await waking;
    if (mine !== round) return ears.stop();
    if (problem) return fail(problem);
    latest = now();
    turns.reset();
    set({ phase: "listening" });
    // The microphone may have taken the sound away.
    await mouth.wake();
    mouth.chime(true);
    deaf = now() + 450;
    void stayAwake();
  },
  stop: () => stop(true),
  /** He tapped: Aether is quiet and listens. */
  tap() {
    const { phase, large } = get();
    if (phase === "asleep" || phase === "failed") return void this.start(large);
    if (!mouth.busy && !answer) return;
    breakIn();
    settle();
  },
  mute(muted: boolean) {
    if (!on()) return;
    mic?.mute(muted);
    set({ muted });
    latest = now();
    loud = 0;
    mouth.duck(false);
    const talking = turns.open && !!clip;
    turns.reset();
    // Whoever says something and then mutes himself wants an answer to it.
    if (muted && talking && get().phase === "hearing") void over();
    else clip = null;
  },
  /** Something he typed while they talk is answered aloud too. */
  write(text: string) {
    if (!on()) return false;
    breakIn();
    turns.reset();
    clip = looked = null;
    void respond(text);
    return true;
  },
  size(large: boolean) {
    set({ large });
  },
  /** Another voice from now on; it says hello. */
  voice(id: string, name: string) {
    const { voices } = useSpeech.getState();
    if (voices) useSpeech.setState({ voices: { ...voices, voice: id } });
    const chosen = api("/settings", { "speech.voice": id }, "PATCH");
    if (!on()) return;
    breakIn();
    settle();
    void chosen.then(
      () =>
        speak(null, {
          text: `Hi, I'm ${name}. How do I sound?`,
          rest: 0,
          aside: true,
          tag: -1,
        }),
      () => {},
    );
  },
  /** How loud each side is just now, from 0 to 1, for the ring. */
  sound() {
    return { his: loud, own: mouth.level() };
  },
  /** How far the voice is: which sentence, and how much of it, from 0 to 1. */
  place(): { sentence: number; share: number } | null {
    const at = mouth.place();
    if (!at || at.tag < 0) return null;
    const { told } = get();
    const to = lines.get(at.tag) ?? at.tag + 1;
    let left =
      at.share *
      told.slice(at.tag, to).reduce((sum, one) => sum + one.text.length, 0);
    for (let index = at.tag; index < to; index++) {
      const length = told[index]?.text.length ?? 1;
      if (left <= length || index === to - 1)
        return { sentence: index, share: Math.min(1, left / length) };
      left -= length;
    }
    return null;
  },
};
