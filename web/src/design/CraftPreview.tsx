import { useState } from "react";
import { CraftView } from "@/components/craft/CraftView";
import { FontBox } from "@/components/craft/FontBox";
import { atFirst, type Now } from "@/components/craft/session";
import type { CraftFont } from "@/lib/craft";

/** A file in its full editor in every state (SPEC §F28), at /design?craft. The editor itself is
 * somebody else's program in a frame: here a sheet stands for it. */

const plan = { ref: "doc:plan", name: "Garden plan.docx" };
const word = { name: "WordCraft", itself: true };
const photo = { name: "PhotoCraft", itself: false };
const font = (name: string, family = name): CraftFont => ({
  name,
  family,
  files: [],
});
const fonts = [
  ...["Avenir Next", "Georgia", "Gill Sans", "Hoefler Text", "Optima"],
].map((name) => font(name));
fonts.push(font("Avenir Next Medium", "Avenir Next"));

type State = Partial<Now> & { noted?: boolean; leaving?: boolean };
const open = { stage: "open", font: "Calibri" } as const;
const WORD: [string, State][] = [
  ["Getting the editor, the first time", { stage: "getting", share: 0.42 }],
  ["It starts", { stage: "starting", share: 1 }],
  ["Open", open],
  ["Saving as he types", { ...open, saving: "changed" }],
  ["Saved", { ...open, saving: "saved" }],
  [
    "The connection is gone",
    { ...open, saving: "failed", problem: "Your Mac didn't answer." },
  ],
  [
    "Something in the file can't be kept",
    { ...open, lost: ["2 charts", "1 SmartArt drawing"], copy: "wanted" },
  ],
  [
    "So his changes went into a copy",
    {
      ...open,
      lost: ["2 charts", "1 SmartArt drawing"],
      copy: "made",
      saving: "saved",
      file: { ref: "doc:copy", name: "Garden plan (WordCraft).docx" },
    },
  ],
  [
    "Closing, with something still to save",
    { ...open, leaving: true, saving: "changed" },
  ],
  [
    "It couldn't be opened",
    { stage: "failed", problem: "WordCraft didn't start." },
  ],
];
const nothing = () => {};

function Shown({
  app,
  file,
  state: { noted = false, leaving = false, ...state },
}: {
  app: typeof word;
  file: typeof plan;
  state: State;
}) {
  const [closed, setClosed] = useState(noted);
  const [chosen, setChosen] = useState(state.font);
  const now = { ...atFirst(file), ...state };
  return (
    <div className="craft-window craft-shown" data-slot="craft-sample">
      <CraftView
        now={now}
        app={app}
        owned
        title={<span className="min-w-0 truncate">{file.name}</span>}
        box={
          app === word && (
            <FontBox
              font={chosen}
              fonts={fonts}
              absent={[
                { font: "Aptos", as: "Inter", url: "https://larch.example" },
              ]}
              disabled={now.stage !== "open" || leaving}
              onChoose={setChosen}
              onDone={nothing}
            />
          )
        }
        noted={closed}
        leaving={leaving}
        onDone={nothing}
        onAsk={nothing}
        onDownload={nothing}
        onOver={nothing}
        onNoted={() => setClosed(true)}
        onAgain={nothing}
        onLeave={nothing}
      >
        <div className="craft-stand" aria-hidden>
          The editor is here
        </div>
      </CraftView>
    </div>
  );
}

export default function CraftPreview() {
  return (
    <div className="design-page">
      <h1 className="mb-6 font-serif text-2xl">A file in its full editor</h1>
      <div className="grid max-w-[1000px] gap-8">
        {WORD.map(([name, state]) => (
          <section key={name} aria-label={name}>
            <h2 className="mb-2 text-sm text-muted-foreground">{name}</h2>
            <Shown app={word} file={plan} state={state} />
          </section>
        ))}
        <section aria-label="One that saves when he says so">
          <h2 className="mb-2 text-sm text-muted-foreground">
            One that saves when he says so
          </h2>
          <Shown
            app={photo}
            file={{ ref: "doc:house", name: "House.jpg" }}
            state={{ stage: "open", saving: "changed" }}
          />
        </section>
      </div>
    </div>
  );
}
