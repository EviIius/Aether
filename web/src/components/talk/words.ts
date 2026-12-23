import type { Phase } from "@/lib/talk/talk";
import type { Look } from "@/lib/talk/ring";
import type { Sentence } from "@/lib/talk/written";

/** A conversation as it's shown, from the store or from /design. */
export type TalkShown = {
  phase: Phase;
  muted: boolean;
  said: string;
  told: Sentence[];
  working: string;
  problem: string;
  /** How loud each side is, and how far the voice has come. */
  sound: () => { his: number; own: number };
  place: () => { sentence: number; share: number } | null;
};

/** What's going on, in a word or two under the ring. */
export function stateWords({ phase, muted, working }: TalkShown) {
  switch (phase) {
    case "starting":
      return "One moment…";
    case "thinking":
      return working ? `${working.replace(/…$/, "")}…` : "Thinking…";
    case "speaking":
      return muted ? "Speaking · you're muted" : "Speaking";
    case "asleep":
      return "Paused. Tap to go on";
    case "failed":
      return "That didn't work";
    default:
      return muted ? "You're muted" : "Listening";
  }
}

/** What stands in the bar's second line while nothing was said yet. */
export function hint({ phase, muted }: TalkShown) {
  if (phase === "starting") return "Waking the voice and the microphone";
  if (phase === "asleep") return "The microphone is off";
  if (muted) return "Your microphone is off";
  return "Say something, or type";
}

export function ringLook({ phase, muted, sound }: TalkShown): Look {
  const { his, own } = sound();
  return {
    mode:
      phase === "starting"
        ? "thinking"
        : phase === "off" || phase === "asleep" || phase === "failed"
          ? "resting"
          : phase,
    muted,
    his,
    own,
  };
}
