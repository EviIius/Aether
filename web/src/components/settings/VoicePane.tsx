import { useEffect, useState } from "react";
import { AudioLines, Check, ChevronDown, Play } from "lucide-react";
import { Button } from "@/components/ui/button";
import {
  Collapsible,
  CollapsibleContent,
  CollapsibleTrigger,
} from "@/components/ui/collapsible";
import { Loading } from "@/components/ui/loading";
import { VoiceBars } from "@/components/speech/ListenButton";
import { api } from "@/lib/api";
import { RATES, speech, useSpeech, type Voices } from "@/lib/speech/player";
import { SelectRow, SettingGroup } from "./rows";
import { OwnVoiceEditor, VoiceMaker } from "./VoiceMaker";

type Voice = NonNullable<Voices["voices"]>[number];

export const rateLabel = (rate: number) =>
  rate === 1 ? "Normal" : rate < 1 ? `Slower, ${rate}×` : `Faster, ${rate}×`;

/** One voice: a tap makes it the one that reads, and lets it say a few words. */
function VoiceRow({
  voice,
  chosen,
  status,
}: {
  voice: Voice;
  chosen: boolean;
  status: "off" | "waiting" | "playing" | "failed";
}) {
  return (
    <button
      type="button"
      role="radio"
      aria-checked={chosen}
      className="inset-row voice-row"
      data-status={status}
      onClick={() => speech.choose(voice.id)}
    >
      <span className="voice-face" aria-hidden>
        {status === "off" || status === "failed" ? (
          <Play fill="currentColor" />
        ) : (
          <VoiceBars live={status === "playing"} />
        )}
      </span>
      <span className="inset-row-text">
        <span className="inset-row-title">{voice.name}</span>
        {voice.about && <small className="inset-row-hint">{voice.about}</small>}
      </span>
      {chosen && <Check className="voice-chosen" aria-hidden />}
    </button>
  );
}

function VoiceList({
  title,
  voices,
  chosen,
}: {
  title: string;
  voices: Voice[];
  chosen?: string;
}) {
  const sample = useSpeech((state) =>
    state.reading?.id.startsWith("sample:")
      ? state.reading.id.slice(7)
      : undefined,
  );
  const status = useSpeech((state) => state.status);
  return (
    <div className="inset-group" role="radiogroup" aria-label={title}>
      {voices.map((voice) => (
        <VoiceRow
          key={voice.id}
          voice={voice}
          chosen={voice.id === chosen}
          status={
            sample !== voice.id
              ? "off"
              : status === "waiting" || status === "playing"
                ? status
                : status === "failed"
                  ? "failed"
                  : "off"
          }
        />
      ))}
    </div>
  );
}

/** There's no voice yet, or it's coming. */
function Offer({ voices }: { voices: Voices }) {
  const { offer, downloading, problem } = voices;
  const coming = downloading != null;
  const size = `${offer?.megabytes ?? 113} MB`;
  return (
    <div className="voice-offer" data-coming={coming || undefined}>
      <span className="speech-mark" aria-hidden>
        <AudioLines />
      </span>
      <p role="status">
        <b>{coming ? "Getting the voices…" : "Aether has no voice yet"}</b>
        <span>
          {coming
            ? `${Math.round(downloading * 100)}% of ${size}`
            : problem
              ? `That didn't work: ${problem}`
              : offer
                ? `${size}, once. They run on your Mac, and nothing that's read leaves it.`
                : "Reading aloud needs Ollama 0.40.9 or later on your Mac."}
        </span>
      </p>
      {!coming && offer && (
        <Button size="sm" onClick={() => void speech.getVoice()}>
          {problem ? "Try again" : "Get the voices"}
        </Button>
      )}
      {coming && (
        <span
          className="speech-coming"
          role="progressbar"
          aria-label="The voices' download"
          aria-valuenow={Math.round(downloading * 100)}
          style={{ transform: `scaleX(${downloading})` }}
        />
      )}
    </div>
  );
}

/** Every voice there is, and the speed: also on /design. */
export function VoiceChoice({ voices }: { voices: Voices }) {
  const rate = useSpeech((state) => state.rate);
  const [fun, setFun] = useState(false);
  const [editing, setEditing] = useState(false);
  if (!voices.ready) return <Offer voices={voices} />;
  const all = voices.voices ?? [];
  const best = all.filter((one) => one.group === "best");
  const own = all.filter((one) => one.group === "own");
  const everyday = all.filter((one) => one.group === "everyday");
  const characters = all.filter((one) => one.group === "character");
  const open = fun || characters.some((one) => one.id === voices.voice);
  return (
    <>
      <p className="set-intro">
        Tap Listen under an answer, on the daily brief or on a meeting's notes,
        and your Mac reads it to you. Tap a voice to hear it; the last one you
        tap is the one that reads.
      </p>
      <SettingGroup label="Speed">
        <SelectRow
          title="Speed"
          value={String(rate)}
          options={RATES.map((one) => ({
            value: String(one),
            label: rateLabel(one),
          }))}
          onChange={(value) => speech.rate(Number(value))}
        />
      </SettingGroup>
      {best.length > 0 && (
        <section className="set-group" aria-label="Best voices">
          <header>
            <h3>Best</h3>
          </header>
          <VoiceList title="Best voices" voices={best} chosen={voices.voice} />
        </section>
      )}
      {voices.makes && (
        <section className="set-group" aria-label="Your voices">
          <header>
            <h3>Yours</h3>
            {own.length > 0 && (
              <button
                type="button"
                className="set-action"
                aria-pressed={editing}
                onClick={() => setEditing(!editing)}
              >
                {editing ? "Done" : "Edit"}
              </button>
            )}
          </header>
          {own.length > 0 &&
            (editing ? (
              <OwnVoiceEditor voices={own} />
            ) : (
              <VoiceList
                title="Voices you made"
                voices={own}
                chosen={voices.voice}
              />
            ))}
          <div className="inset-group voice-new">
            <VoiceMaker />
          </div>
        </section>
      )}
      {everyday.length > 0 && (
        <section className="set-group" aria-label="Voices">
          <header>
            <h3>{best.length ? "Quick" : "Voices"}</h3>
          </header>
          <VoiceList title="Voices" voices={everyday} chosen={voices.voice} />
        </section>
      )}
      {characters.length > 0 && (
        <Collapsible asChild open={open} onOpenChange={setFun}>
          <section className="set-group" aria-label="For fun">
            <header>
              <h3>
                <CollapsibleTrigger className="voice-fun">
                  For fun <ChevronDown aria-hidden />
                </CollapsibleTrigger>
              </h3>
            </header>
            <CollapsibleContent>
              <VoiceList
                title="Voices for fun"
                voices={characters}
                chosen={voices.voice}
              />
            </CollapsibleContent>
          </section>
        </Collapsible>
      )}
      <p className="set-note">
        The voices run on your Mac. What's read never leaves it, and none of it
        is kept.
      </p>
    </>
  );
}

/** Settings › Voice: who reads aloud, and how fast. */
export function VoicePane() {
  const voices = useSpeech((state) => state.voices);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    speech.voices().then(
      ({ voices }) => {
        // The best ones take a moment to load: that's done before the first tap.
        const best = voices?.find((one) => one.group === "best");
        if (best)
          void api(
            `/speech/wake?ears=false&voice=${encodeURIComponent(best.id)}`,
            {},
          ).catch(() => {});
      },
      () => setFailed(true),
    );
    // A sample stops with its page.
    return () => {
      if (useSpeech.getState().reading?.id.startsWith("sample:")) speech.stop();
    };
  }, []);
  if (voices) return <VoiceChoice voices={voices} />;
  return failed ? (
    <p className="set-note" role="alert">
      Your Mac didn't answer. Close Settings and try again.
    </p>
  ) : (
    <Loading label="Looking for voices…" rows={4} />
  );
}
