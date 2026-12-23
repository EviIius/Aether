import { TalkBarCard } from "@/components/talk/TalkBar";
import { TalkScreen } from "@/components/talk/TalkView";
import type { TalkShown } from "@/components/talk/words";
import type { Voices } from "@/lib/speech/player";
import type { Sentence } from "@/lib/talk/written";

/** A conversation in every state (SPEC §F26), at /design?talk, with invented voices. */

const told: Sentence[] = [
  "Leasing usually wins if you want a new car every three years.",
  "You pay less a month, but you never own it, and going over the mileage gets expensive.",
  "If you'd keep it for six years or more, buying is cheaper.",
].map((text) => ({ text, rest: 90, part: 0 }));

/** Someone talking: louder and softer, with a breath now and then. */
const chatter = (loud: number) => () => {
  const t = performance.now() / 1000;
  const breath = Math.max(0, Math.sin(t * 1.7) + 0.55) / 1.55;
  return loud * breath * (0.55 + 0.45 * Math.abs(Math.sin(t * 9.1)));
};
const silence = () => 0;
const view = (
  state: Partial<TalkShown>,
  his = silence,
  own = silence,
): TalkShown => ({
  phase: "listening",
  muted: false,
  said: "",
  told: [],
  working: "",
  problem: "",
  place: () => null,
  sound: () => ({ his: his(), own: own() }),
  ...state,
});
const said = "Should I lease or buy the next car?";
const STATES: [string, TalkShown][] = [
  ["Getting ready", view({ phase: "starting" })],
  ["Listening", view({})],
  ["He talks", view({ phase: "hearing" }, chatter(0.12))],
  [
    "It looks something up",
    view({ phase: "thinking", said, working: "Searching the web" }),
  ],
  [
    "It speaks",
    view(
      {
        phase: "speaking",
        said,
        told,
        place: () => ({ sentence: 1, share: 0.45 }),
      },
      silence,
      chatter(0.2),
    ),
  ],
  [
    "Muted",
    view({ muted: true, said, told, place: () => ({ sentence: 2, share: 1 }) }),
  ],
  ["Asleep", view({ phase: "asleep" })],
  [
    "No microphone",
    view({
      phase: "failed",
      problem:
        "Aether isn't allowed to use the microphone. Allow it for this site in your browser's settings.",
    }),
  ],
];
const voices: Voices = {
  ready: true,
  hears: true,
  makes: false,
  voice: "breeze/mara",
  offer: null,
  downloading: null,
  problem: null,
  voices: [
    {
      id: "breeze/mara",
      name: "Mara",
      about: "American, warm and clear",
      group: "best",
    },
    {
      id: "breeze/theo",
      name: "Theo",
      about: "American, calm and low",
      group: "best",
    },
  ],
};
const nothing = () => {};

export default function TalkPreview() {
  const only = new URLSearchParams(location.search).get("state");
  const shown = STATES.filter(([name]) => !only || name === only);
  return (
    <div className="design-page">
      <h1 className="mb-6 font-serif text-2xl">Talking with Aether</h1>
      <h2 className="mb-3 text-lg">As a bar</h2>
      <div className="mb-10 grid grid-cols-[minmax(0,1fr)] gap-4">
        {shown.map(([name, state]) => (
          <figure key={name} aria-label={`${name}, as a bar`}>
            <figcaption className="mb-2 text-xs text-fg-2">{name}</figcaption>
            <TalkBarCard view={state} />
          </figure>
        ))}
      </div>
      <h2 className="mb-3 text-lg">Over the whole screen</h2>
      <div className="flex flex-wrap gap-8">
        {shown.map(([name, state]) => (
          <figure key={name} aria-label={name}>
            <figcaption className="mb-2 text-xs text-fg-2">{name}</figcaption>
            <div className="convo-frame">
              <TalkScreen
                view={state}
                voices={voices}
                onSmall={nothing}
                onType={nothing}
              />
            </div>
          </figure>
        ))}
      </div>
    </div>
  );
}
