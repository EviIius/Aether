import { create } from "zustand";
import { api, ApiError } from "@/lib/api";
import type { components } from "@/lib/api-types";
import { markUnfinished } from "@/lib/pwa";
import type { Passage } from "./passages";

/** Reading aloud (SPEC §F25). One sound element plays an answer passage by passage: each is
 * made on the Mac when it's near, and played from memory. It goes on while he looks at
 * something else, and when the phone is locked. */

export type Voices = components["schemas"]["SpeechState"];
export const RATES = [0.8, 1, 1.2, 1.5, 1.75, 2];

/** What is read, and where it stands. */
export type Reading = {
  /** "answer:<message id>", "brief:<message id>", "notes:<recording id>", "sample:<voice>". */
  id: string;
  /** Its name, for the player and the lock screen. */
  title: string;
  /** Where it stands in Aether. */
  path?: string;
};

export type Status =
  /** Nothing is read. */
  | "off"
  /** There's no voice yet: the player offers to get one. */
  | "voiceless"
  /** Its next passage isn't there yet. */
  | "waiting"
  | "playing"
  | "paused"
  | "failed";

type State = {
  /** Whether there's a voice, or one could be had: without, nothing offers to read. */
  can: boolean;
  voices: Voices | null;
  reading: Reading | null;
  status: Status;
  /** The passage that's read, how many there are, and the part of a brief it's from. */
  at: number;
  count: number;
  key?: string;
  /** Seconds left at normal speed, and how much is read, from 0 to 1. */
  left: number;
  share: number;
  /** More is on its way: the answer is still being written. */
  more: boolean;
  /** The page keeps up with the voice until he scrolls by hand. */
  follows: boolean;
  rate: number;
  problem: string;
};

export const useSpeech = create<State>(() => ({
  can: false,
  voices: null,
  reading: null,
  status: "off",
  at: 0,
  count: 0,
  left: 0,
  share: 0,
  more: false,
  follows: true,
  rate: 1,
  problem: "",
}));
const set = useSpeech.setState;
const get = useSpeech.getState;

type Clip = { url: string; seconds: number };
const AHEAD = 3;
export const LEAVES = 240; // Milliseconds the player takes to go.
const PACE = 1 / 15; // Seconds a character takes until the voice is known.

/** A moment of silence. A page may only start a sound from a tap: this is played in the tap
 * itself, and the same element may play whatever comes later. */
function silence() {
  const frames = 800;
  const bytes = new DataView(new ArrayBuffer(44 + frames));
  const word = (at: number, text: string) =>
    [...text].forEach((c, i) => bytes.setUint8(at + i, c.charCodeAt(0)));
  word(0, "RIFF");
  bytes.setUint32(4, 36 + frames, true);
  word(8, "WAVEfmt ");
  bytes.setUint32(16, 16, true);
  bytes.setUint16(20, 1, true);
  bytes.setUint16(22, 1, true);
  bytes.setUint32(24, 8000, true);
  bytes.setUint32(28, 8000, true);
  bytes.setUint16(32, 1, true);
  bytes.setUint16(34, 8, true);
  word(36, "data");
  bytes.setUint32(40, frames, true);
  for (let i = 0; i < frames; i++) bytes.setUint8(44 + i, 128);
  return URL.createObjectURL(new Blob([bytes.buffer], { type: "audio/wav" }));
}

let sound: HTMLAudioElement | undefined;
let quiet: string | undefined;
/** Which reading this is: what an earlier one still waits for is dropped. */
let turn = 0;
let passages: Passage[] = [];
let ids: (string | null)[] = [];
let voice: string | undefined;
let clips = new Map<number, Promise<Clip>>();
let here = new Map<number, Clip>();
let seconds = new Map<number, number>();
/** The passage that's in the sound element, or -1 for the silence. */
let playing = -1;
/** He paused before the next passage was there. */
let held = false;
let asking: Promise<void> = Promise.resolve();
let events: EventSource | undefined;
/** When he last chose a speed here. */
let changed = 0;

const SAMPLE = "sample:";
const HELLO =
  "Good morning. It's 28 degrees outside, and two of your meetings moved to Thursday. Want to hear what changed?";
const isSample = () => !!get().reading?.id.startsWith(SAMPLE);

function element() {
  if (sound) return sound;
  const audio = new Audio();
  audio.preload = "auto";
  audio.addEventListener("ended", () => {
    if (playing >= 0) advance(playing + 1);
  });
  audio.addEventListener("timeupdate", tell);
  // A call, a headphone pulled out: the phone pauses it, and so says the player.
  audio.addEventListener("pause", () => {
    if (playing >= 0 && !audio.ended && get().status === "playing")
      set({ status: "paused" });
  });
  audio.addEventListener("playing", () => {
    if (playing >= 0) set({ status: "playing" });
  });
  audio.addEventListener("error", () => {
    if (playing >= 0) fail("This passage couldn't be played.");
  });
  return (sound = audio);
}

const guess = (n: number) => {
  const known = seconds.get(n);
  if (known !== undefined) return known;
  let took = 0;
  let characters = 0;
  for (const [index, one] of seconds) {
    took += one;
    characters += passages[index]?.text.length ?? 0;
  }
  const pace = characters > 80 ? took / characters : PACE;
  return (passages[n]?.text.length ?? 0) * pace;
};

/** How far it is, for the player and the lock screen. */
function tell() {
  const { at, reading, status } = get();
  if (!reading || status === "off") return;
  let before = 0;
  let whole = 0;
  passages.forEach((_, n) => {
    const length = guess(n);
    whole += length;
    if (n < at) before += length;
  });
  const now = before + (playing === at ? (sound?.currentTime ?? 0) : 0);
  set({
    left: Math.max(0, whole - now),
    share: whole ? Math.min(1, now / whole) : 0,
    key: passages[at]?.key,
  });
  if (whole && "mediaSession" in navigator)
    try {
      navigator.mediaSession.setPositionState({
        duration: whole,
        position: Math.min(whole, now),
        playbackRate: get().rate,
      });
    } catch {
      // An older browser: the lock screen shows no time.
    }
}

/** The sound of a passage, from the Mac. */
function clip(n: number): Promise<Clip> {
  const known = clips.get(n);
  if (known) return known;
  const mine = turn;
  const load = async (again = false): Promise<Clip> => {
    const response = await fetch(`/api/speech/${ids[n]}`);
    if (response.status === 404 && !again) {
      // Aether started again meanwhile: it's told once more what there is to read.
      await tellPassages(0);
      return load(true);
    }
    if (!response.ok) {
      const data = await response.json().catch(() => null);
      throw new ApiError("speech", data?.error?.message ?? "No answer");
    }
    const one = {
      url: URL.createObjectURL(await response.blob()),
      seconds: Number(response.headers.get("X-Seconds")) || 0,
    };
    if (mine !== turn) {
      URL.revokeObjectURL(one.url);
      throw new ApiError("gone", "Another reading began");
    }
    here.set(n, one);
    if (one.seconds) seconds.set(n, one.seconds);
    return one;
  };
  const promise = load();
  clips.set(n, promise);
  promise.catch(() => {
    if (mine === turn) clips.delete(n);
  });
  return promise;
}

/** Gets the next few ready, and lets go of what's long been read. */
function ahead(n: number) {
  let wanted = AHEAD;
  for (let next = n + 1; next < ids.length && wanted; next++)
    if (ids[next]) {
      wanted--;
      clip(next).catch(() => {});
    }
  for (const [index, one] of here)
    if (index < n - 2 || index > n + 2 * AHEAD) {
      URL.revokeObjectURL(one.url);
      here.delete(index);
      clips.delete(index);
    }
}

async function tellPassages(from: number) {
  const { ids: made } = await api<components["schemas"]["SpeechMade"]>(
    "/speech",
    {
      passages: passages.slice(from).map(({ text, rest }) => ({ text, rest })),
      voice: voice ?? null,
    },
  );
  ids = [...ids.slice(0, from), ...made];
}

function fail(problem: string) {
  held = true;
  set({ status: "failed", problem });
}

const reason = (error: unknown) =>
  error instanceof ApiError && error.message
    ? error.message
    : "Your Mac didn't answer.";

/** Plays a passage's sound, which is here. In the background a phone only lets the next one
 * begin right when the last one ends, so nothing waits in here. */
function play(n: number, one: Clip) {
  const audio = element();
  playing = n;
  audio.src = one.url;
  audio.defaultPlaybackRate = audio.playbackRate = get().rate;
  audio.play().catch((error: unknown) => {
    // Another passage took its place, or the phone wants a tap first.
    if (playing === n && (error as Error)?.name === "NotAllowedError")
      set({ status: "paused" });
  });
  set({ status: "playing", at: n, problem: "" });
  tell();
  ahead(n);
}

/** Goes on with a passage, or waits for it. */
function advance(n: number) {
  const mine = turn;
  while (n < ids.length && !ids[n]) n++;
  if (n >= passages.length) {
    if (get().more) set({ status: "waiting", at: passages.length });
    else finish();
    return;
  }
  const ready = here.get(n);
  if (ready && !held) return play(n, ready);
  set({ at: n, status: held ? "paused" : "waiting" });
  playing = -1;
  sound?.pause();
  tell();
  // Its id may still be on its way.
  void asking
    .then(() => (mine === turn && ids[n] ? clip(n) : undefined))
    .then(
      (one) => {
        if (mine !== turn || get().at !== n || playing === n) return;
        if (!one) advance(n + 1);
        else if (!held) play(n, one);
      },
      (error: unknown) => {
        if (mine === turn && get().at === n) fail(reason(error));
      },
    );
}

function clear() {
  turn++;
  for (const one of here.values()) URL.revokeObjectURL(one.url);
  passages = [];
  ids = [];
  voice = undefined;
  clips = new Map();
  here = new Map();
  seconds = new Map();
  playing = -1;
  held = false;
  asking = Promise.resolve();
}

function finish() {
  clear();
  if (sound) {
    sound.pause();
    sound.removeAttribute("src");
    sound.load();
  }
  session("auto");
  if ("mediaSession" in navigator) {
    navigator.mediaSession.metadata = null;
    navigator.mediaSession.playbackState = "none";
  }
  // What it read stays a moment, for the player to leave with.
  set({ status: "off" });
  const mine = turn;
  setTimeout(() => {
    if (mine === turn)
      set({ reading: null, at: 0, count: 0, key: undefined, more: false });
  }, LEAVES);
}

/** After dictation an iPhone may still be set up for the microphone, and sound quiet. */
function session(type: "playback" | "auto") {
  const audio = (navigator as { audioSession?: { type: string } }).audioSession;
  if (audio) audio.type = type;
}

/** The lock screen, the headphones and the Mac's media keys. */
function controls(reading: Reading) {
  if (!("mediaSession" in navigator)) return;
  const media = navigator.mediaSession;
  media.metadata = new MediaMetadata({
    title: reading.title,
    artist: "Aether",
    artwork: [
      { src: "/icons/icon-512.png", sizes: "512x512", type: "image/png" },
    ],
  });
  const actions: [MediaSessionAction, () => void][] = [
    ["play", () => speech.resume()],
    ["pause", () => speech.pause()],
    ["stop", () => speech.stop()],
    ["previoustrack", () => speech.skip(-1)],
    ["nexttrack", () => speech.skip(1)],
    ["seekbackward", () => speech.skip(-1)],
    ["seekforward", () => speech.skip(1)],
  ];
  for (const [action, run] of actions)
    try {
      media.setActionHandler(action, run);
    } catch {
      // Not every browser knows every action.
    }
}

useSpeech.subscribe((now, before) => {
  if (now.status === before.status) return;
  // A new version of Aether waits until it has been read.
  markUnfinished(
    "speech",
    now.status === "playing" || now.status === "waiting",
  );
  if ("mediaSession" in navigator)
    navigator.mediaSession.playbackState =
      now.status === "playing"
        ? "playing"
        : now.status === "off"
          ? "none"
          : "paused";
});

export const speech = {
  /** Reads something from its start. Call it in the tap itself: only there may a page start
   * a sound. `more` when the answer is still being written. */
  read(
    reading: Reading,
    what: Passage[],
    options: {
      more?: boolean;
      voice?: string;
      follows?: boolean;
      /** What has to have happened before its sound can be asked for. */
      after?: Promise<unknown>;
    } = {},
  ) {
    clear();
    voice = options.voice;
    if (options.after) asking = options.after.then(() => {});
    const audio = element();
    audio.src = quiet ??= silence();
    void audio.play().catch(() => {});
    session("playback");
    set({
      reading,
      status: "waiting",
      at: 0,
      count: 0,
      left: 0,
      share: 0,
      more: !!options.more,
      follows: options.follows ?? true,
      problem: "",
    });
    controls(reading);
    this.add(what);
  },
  /** More of what's read now; `done` when that was all of it. */
  add(what: Passage[], done = false) {
    const mine = turn;
    const from = passages.length;
    passages = [...passages, ...what];
    set({ count: passages.length, more: done ? false : get().more });
    if (!what.length) {
      if (done && get().status === "waiting" && get().at >= passages.length)
        finish();
      return;
    }
    asking = asking.then(async () => {
      if (mine !== turn) return;
      await tellPassages(from);
    });
    const waits = get().status === "waiting" && get().at >= from;
    asking.catch((error: unknown) => {
      if (mine !== turn) return;
      if (error instanceof ApiError && error.code === "speech_missing")
        void offer();
      else fail(reason(error));
      asking = Promise.resolve();
    });
    if (waits)
      void asking.then(
        () => mine === turn && advance(from),
        () => {},
      );
  },
  pause() {
    held = true;
    sound?.pause();
    if (["playing", "waiting"].includes(get().status))
      set({ status: "paused" });
  },
  /** Goes on; from a tap. */
  resume() {
    const { status, at } = get();
    held = false;
    if (status === "failed") {
      clips.delete(at);
      if (!ids.length && passages.length) {
        const again = passages;
        passages = [];
        set({ status: "waiting", at: 0 });
        this.add(again);
      } else advance(at);
    } else if (status === "paused") {
      session("playback");
      if (playing === at && sound) {
        set({ status: "playing" });
        void sound.play().catch(() => set({ status: "paused" }));
      } else advance(at);
    }
  },
  toggle() {
    if (get().status === "playing" || get().status === "waiting") this.pause();
    else this.resume();
  },
  /** The passage before or after; back at first to the start of this one. */
  skip(by: 1 | -1) {
    const { at, reading } = get();
    if (!reading || !passages.length) return;
    if (by < 0 && playing === at && (sound?.currentTime ?? 0) > 2.5) {
      sound!.currentTime = 0;
      tell();
      return;
    }
    let next = at + by;
    while (next > 0 && next < ids.length && !ids[next]) next += by;
    next = Math.max(0, next);
    if (next >= passages.length && !get().more) return finish();
    const was = held;
    held = false;
    if (was) {
      // It stays paused, at the other passage.
      held = true;
      sound?.pause();
      playing = -1;
      set({ at: Math.min(next, passages.length - 1), status: "paused" });
      tell();
    } else advance(next);
  },
  stop: finish,
  rate(rate: number) {
    if (sound) sound.defaultPlaybackRate = sound.playbackRate = rate;
    set({ rate });
    changed = Date.now();
    tell();
    void api("/settings", { "speech.rate": rate }, "PATCH").catch(() => {});
  },
  /** A voice says a few words. It may have to be made first, `after` which it can. */
  sample(id: string, after?: Promise<unknown>) {
    const { voices } = get().voices ?? {};
    const title = voices?.find((one) => one.id === id)?.name ?? "";
    this.read({ id: SAMPLE + id, title }, [{ text: HELLO, rest: 0 }], {
      voice: id,
      after,
    });
  },
  /** Another voice, from here on. What's being read goes on in it; otherwise it says a few
   * words, so choosing is listening. */
  choose(id: string) {
    const { voices, reading, status, at } = get();
    if (voices) set({ voices: { ...voices, voice: id } });
    void api("/settings", { "speech.voice": id }, "PATCH").catch(() => {});
    const busy =
      reading &&
      !["off", "failed", "voiceless"].includes(status) &&
      !isSample();
    if (!busy) {
      this.sample(id);
      return;
    }
    // The passages that are to come are told again, in the new voice.
    const { more } = get();
    const what = passages;
    clear();
    held = false;
    passages = what;
    ids = what.map(() => null);
    set({ status: "waiting", at, more });
    sound?.pause();
    const mine = turn;
    asking = tellPassages(0);
    asking.then(
      () => mine === turn && advance(at),
      (error: unknown) => mine === turn && fail(reason(error)),
    );
  },
  /** The page keeps up with the voice again, or he looks elsewhere. */
  follow(follows: boolean) {
    if (get().follows !== follows) set({ follows });
  },
  /** What he chose on this or another device. */
  prefer(settings: Record<string, unknown>) {
    const rate = Number(settings["speech.rate"]);
    // What was read from the Mac a moment ago may be older than what he just chose.
    if (RATES.includes(rate) && Date.now() - changed > 5000) set({ rate });
  },
  /** Which voices there are. */
  async voices(): Promise<Voices> {
    const voices = await api<Voices>("/speech");
    set({ voices, can: voices.ready || !!voices.offer });
    if (voices.downloading != null) watch();
    return voices;
  },
  /** He wants the voice that's offered: Ollama downloads it, then what he wanted read is. */
  async getVoice() {
    try {
      const voices = await api<Voices>("/speech/voice", {});
      set({ voices });
      watch();
    } catch (error) {
      const { voices } = get();
      if (voices) set({ voices: { ...voices, problem: reason(error) } });
    }
  },
};

async function offer() {
  const voices = await speech.voices().catch(() => null);
  if (voices?.ready) speech.resume();
  else if (voices?.offer) set({ status: "voiceless" });
  else fail("This Mac has no voice for it.");
}

/** Follows a voice's download until it's there, or stopped. */
function watch() {
  if (events) return;
  const source = (events = new EventSource("/api/speech/events"));
  source.addEventListener("speech.state", (event) => {
    const voices = JSON.parse((event as MessageEvent<string>).data) as Voices;
    set({ voices, can: voices.ready || !!voices.offer });
    if (voices.downloading != null) return;
    source.close();
    events = undefined;
    if (voices.ready && get().status === "voiceless") {
      set({ status: "failed" });
      speech.resume();
    }
  });
}
