import { useEffect, useId, useRef, useState } from "react";
import { Plus, Trash2 } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import {
  Collapsible,
  CollapsibleContent,
  CollapsibleTrigger,
} from "@/components/ui/collapsible";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { VoiceBars } from "@/components/speech/ListenButton";
import { api } from "@/lib/api";
import { speech, useSpeech, type Voices } from "@/lib/speech/player";

type Voice = NonNullable<Voices["voices"]>[number];
const IDEAS: [string, string][] = [
  [
    "Sea captain",
    "An old sea captain with a gravelly voice, slow and amused, who has seen it all.",
  ],
  [
    "Bedtime story",
    "A gentle man in his sixties with a soft, low voice, unhurried, as if reading a bedtime story.",
  ],
  [
    "Old newsreel",
    "A brisk newsreader from the 1940s, bright and clipped, full of enthusiasm.",
  ],
  [
    "Dry wit",
    "A woman in her fifties with a low, dry voice and a slight Scottish accent, quietly funny.",
  ],
];
const fresh = () =>
  "own-" + crypto.randomUUID().replaceAll("-", "").slice(0, 8);
const put = (id: string, name: string) =>
  api<Voices>(`/speech/voices/${id}`, { name }, "PUT");
const show = (voices: Voices) => useSpeech.setState({ voices });
const problemOf = (error: unknown) =>
  error instanceof Error ? error.message : "That didn't work. Try again.";

/** A voice of his own: he says how it should sound, hears it, tries again, and keeps it under
 * a name (server: speech/own.py). */
export function VoiceMaker() {
  const [open, setOpen] = useState(false);
  const [id, setId] = useState(fresh);
  const [sounds, setSounds] = useState("");
  /** What was heard last, and which take of it. */
  const [heard, setHeard] = useState({ sounds: "", take: 0 });
  const [name, setName] = useState("");
  const [keeping, setKeeping] = useState(false);
  const field = useRef<HTMLTextAreaElement>(null);
  const label = useId();
  const mine = useSpeech(
    ({ reading }) => reading?.id === `sample:breeze/${id}`,
  );
  const status = useSpeech((state) => state.status);
  const problem = useSpeech((state) => state.problem);
  const making = mine && status === "waiting";
  const playing = mine && status === "playing";
  const text = sounds.trim();
  const made = !!heard.take && heard.sounds === text;

  const hear = (take: number) => {
    setHeard({ sounds: text, take });
    // In the tap itself: only there may a page start a sound. The voice is made meanwhile.
    speech.sample(
      `breeze/${id}`,
      api("/speech/voices", { id, sounds: text, take }),
    );
  };
  const keep = async () => {
    setKeeping(true);
    try {
      show(await put(id, name.trim()));
      speech.choose(`breeze/${id}`);
      setOpen(false);
      setId(fresh());
      setSounds("");
      setName("");
      setHeard({ sounds: "", take: 0 });
    } catch (error) {
      toast.error(problemOf(error));
    } finally {
      setKeeping(false);
    }
  };
  useEffect(() => {
    if (open) field.current?.focus({ preventScroll: true });
  }, [open]);
  return (
    <Collapsible open={open} onOpenChange={setOpen}>
      <CollapsibleTrigger className="inset-row voice-row voice-make">
        <span className="voice-face" aria-hidden>
          <Plus />
        </span>
        <span className="inset-row-text">
          <span className="inset-row-title">Make a voice</span>
          <small className="inset-row-hint">
            Describe it, and your Mac makes it
          </small>
        </span>
      </CollapsibleTrigger>
      <CollapsibleContent>
        <div className="voice-maker">
          <label htmlFor={label}>How should it sound?</label>
          <Textarea
            id={label}
            ref={field}
            rows={3}
            maxLength={300}
            value={sounds}
            placeholder="A calm woman in her fifties with a low, dry voice"
            onChange={(event) => setSounds(event.target.value)}
          />
          {!text && (
            <div className="voice-ideas" role="group" aria-label="Ideas">
              {IDEAS.map(([title, idea]) => (
                <button
                  key={title}
                  type="button"
                  onClick={() => setSounds(idea)}
                >
                  {title}
                </button>
              ))}
            </div>
          )}
          {text && (
            <div className="voice-tries">
              <Button
                type="button"
                variant={made ? "outline" : "default"}
                disabled={text.length < 10}
                onClick={() =>
                  making || playing
                    ? speech.stop()
                    : hear(made ? heard.take : 1)
                }
              >
                {(making || playing) && <VoiceBars live={playing} />}
                {making
                  ? "Making it…"
                  : playing
                    ? "Stop"
                    : made
                      ? "Hear it again"
                      : "Hear it"}
              </Button>
              {made && (
                <Button
                  type="button"
                  variant="outline"
                  disabled={making}
                  onClick={() => hear(heard.take + 1)}
                >
                  Another take
                </Button>
              )}
            </div>
          )}
          {mine && status === "failed" && (
            <p className="voice-problem" role="alert">
              {problem}
            </p>
          )}
          {made && !making && status !== "failed" && (
            <form
              className="voice-keep"
              onSubmit={(event) => {
                event.preventDefault();
                if (name.trim()) void keep();
              }}
            >
              <Input
                aria-label="Name"
                placeholder="Give it a name"
                maxLength={40}
                value={name}
                onChange={(event) => setName(event.target.value)}
              />
              <Button type="submit" disabled={!name.trim() || keeping}>
                Keep it
              </Button>
            </form>
          )}
        </div>
      </CollapsibleContent>
    </Collapsible>
  );
}

/** The voices he made, to rename or remove. */
export function OwnVoiceEditor({ voices }: { voices: Voice[] }) {
  const attempt = async (work: Promise<Voices>, done?: string) => {
    try {
      show(await work);
      if (done) toast(done);
    } catch (error) {
      toast.error(problemOf(error));
    }
  };
  return (
    <ul className="inset-group" aria-label="Your voices">
      {voices.map(({ id, name }) => {
        const own = id.replace("breeze/", "");
        return (
          <li key={id} className="inset-row voice-edit">
            <Input
              aria-label={`Name of ${name}`}
              defaultValue={name}
              maxLength={40}
              onBlur={(event) => {
                const wanted = event.target.value.trim();
                if (!wanted) event.target.value = name;
                else if (wanted !== name) void attempt(put(own, wanted));
              }}
              onKeyDown={(event) =>
                event.key === "Enter" && event.currentTarget.blur()
              }
            />
            <Button
              type="button"
              variant="ghost"
              size="icon"
              aria-label={`Remove ${name}`}
              onClick={() =>
                void attempt(
                  api<Voices>(`/speech/voices/${own}`, undefined, "DELETE"),
                  `${name} is gone`,
                )
              }
            >
              <Trash2 aria-hidden />
            </Button>
          </li>
        );
      })}
    </ul>
  );
}
