import { VoiceChoice } from "@/components/settings/VoicePane";
import { VoiceBars } from "@/components/speech/ListenButton";
import {
  SpeechPlayer,
  type SpeechBarView,
} from "@/components/speech/SpeechBar";
import type { Voices } from "@/lib/speech/player";

/** Reading aloud in every state (SPEC §F25), at /design?speech: the player, the voice it may
 * still have to get, and the voices to choose from. */

const base: SpeechBarView = {
  status: "playing",
  reading: { id: "design", title: "Garden co-op 12: The Fence and the Fees" },
  share: 0.42,
  left: 170,
  more: false,
  at: 3,
  rate: 1,
  problem: "",
  voices: null,
};
const offer: Voices = {
  ready: false,
  voice: "",
  voices: [],
  hears: false,
  makes: false,
  offer: { name: "Phonon", megabytes: 113 },
  downloading: null,
  problem: null,
};
const STATES: [string, Partial<SpeechBarView>][] = [
  ["Getting ready", { status: "waiting", share: 0, at: 0 }],
  ["Reading", {}],
  ["Paused, at another speed", { status: "paused", share: 0.7, rate: 1.5 }],
  ["Reading along while it's written", { more: true, share: 0.9 }],
  [
    "Something went wrong",
    { status: "failed", problem: "Your Mac didn't answer." },
  ],
  ["No voice yet", { status: "voiceless", voices: offer }],
  [
    "The voice is coming",
    { status: "voiceless", voices: { ...offer, downloading: 0.46 } },
  ],
  [
    "The download stopped",
    {
      status: "voiceless",
      voices: { ...offer, problem: "no space left on device" },
    },
  ],
];
const person = (
  id: string,
  about: string,
  group: "best" | "everyday" | "character" = "everyday",
) => ({ id: `phonon/${id}`, name: id, about, group });
const voices: Voices = {
  ...offer,
  ready: true,
  voice: "phonon/Hadley",
  offer: null,
  voices: [
    person("Hadley", "American, calm and even"),
    person("Preston", "American, steady and focused"),
    person("Hugh", "British, soft and sincere"),
    person("Old Mortlake", "A gravedigger, half whispering", "character"),
  ],
};

export default function SpeechPreview() {
  return (
    <div className="design-page">
      <h1 className="mb-6 font-serif text-2xl">Reading aloud</h1>
      <div className="grid grid-cols-[minmax(0,1fr)] gap-10">
        <section
          aria-label="The player"
          className="grid grid-cols-[minmax(0,1fr)] gap-5"
        >
          <h2 className="text-lg">The player</h2>
          {STATES.map(([name, state]) => (
            <figure key={name} aria-label={name}>
              <figcaption className="mb-2 text-xs text-fg-2">{name}</figcaption>
              <SpeechPlayer view={{ ...base, ...state }} />
            </figure>
          ))}
        </section>
        <section aria-label="The passage that's read">
          <h2 className="mb-3 text-lg">The passage that's read</h2>
          <div className="prose-answer" data-spoken>
            <p>
              Backups are kept for 14 days instead of 30.{" "}
              <mark className="spoken-sample">
                Month-end copies move to cold storage by themselves.
              </mark>{" "}
              Priya writes the note for the team.
            </p>
          </div>
          <p className="mt-3 flex items-center gap-2 text-sm text-brand">
            <VoiceBars live={false} /> Listen, while it reads
          </p>
        </section>
        <section
          aria-label="The voices"
          className="grid max-w-lg gap-5"
          data-slot="voices"
        >
          <h2 className="text-lg">The voices</h2>
          <VoiceChoice voices={voices} />
          <VoiceChoice voices={offer} />
        </section>
      </div>
    </div>
  );
}
