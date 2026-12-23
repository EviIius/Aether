import { useNavigate } from "react-router";
import {
  AudioLines,
  LoaderCircle,
  Pause,
  Play,
  RotateCcw,
  SkipBack,
  SkipForward,
  X,
} from "lucide-react";
import { IconButton } from "@/components/app/IconButton";
import { Button } from "@/components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuRadioGroup,
  DropdownMenuRadioItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import {
  RATES,
  speech,
  useSpeech,
  type Reading,
  type Status,
  type Voices,
} from "@/lib/speech/player";
import { useUI } from "@/stores/ui";

const RING = 2 * Math.PI * 19;

/** "3 min left": calm, not a countdown. */
export function timeLeft(seconds: number, rate = 1) {
  const left = seconds / rate;
  if (left < 50) return "Less than a minute left";
  return `${Math.round(left / 60) || 1} min left`;
}

export type SpeechBarView = {
  status: Status;
  reading: Reading;
  share: number;
  left: number;
  more: boolean;
  at: number;
  rate: number;
  problem: string;
  voices: Voices | null;
};

/** What it says under the name of what's read. */
function told(view: SpeechBarView) {
  if (view.status === "failed") return view.problem;
  if (view.status === "waiting" && !view.share)
    return view.more ? "Listening along…" : "Getting ready…";
  if (view.more) return "Reading along";
  const left = timeLeft(view.left, view.rate);
  return view.status === "paused" ? `Paused · ${left}` : left;
}

/** There's no voice yet: what it is, how big, and one tap to have it. */
function VoiceOffer({ voices }: { voices: Voices }) {
  const { offer, downloading, problem } = voices;
  const coming = downloading != null;
  return (
    <>
      <span className="speech-mark" aria-hidden>
        <AudioLines />
      </span>
      <span className="speech-text" role="status">
        <b>{coming ? "Getting the voice…" : "Aether needs a voice first"}</b>
        <span>
          {coming
            ? `${Math.round(downloading * 100)}% of ${offer?.megabytes ?? 113} MB`
            : problem
              ? `That didn't work: ${problem}`
              : `${offer?.megabytes ?? 113} MB, once. It runs on your Mac.`}
        </span>
      </span>
      {!coming && (
        <Button size="sm" onClick={() => void speech.getVoice()}>
          {problem ? "Try again" : "Get it"}
        </Button>
      )}
      {coming && (
        <span
          className="speech-coming"
          role="progressbar"
          aria-label="The voice's download"
          aria-valuenow={Math.round(downloading * 100)}
          style={{ transform: `scaleX(${downloading})` }}
        />
      )}
    </>
  );
}

/** The player, drawn from what it's given (also on /design). */
export function SpeechPlayer({
  view,
  floating = false,
  leaving = false,
  onShow,
}: {
  view: SpeechBarView;
  floating?: boolean;
  leaving?: boolean;
  /** To the passage that's read. */
  onShow?: () => void;
}) {
  const { status, reading, share, rate } = view;
  const live = status === "playing" || status === "waiting";
  const label = status === "failed" ? "Try again" : live ? "Pause" : "Go on";
  return (
    <div
      className="speech-bar"
      data-state={status}
      data-floating={floating || undefined}
      data-leaving={leaving || undefined}
      role="region"
      aria-label="Reading aloud"
      inert={leaving}
    >
      <div className="speech-card">
        {status === "voiceless" && view.voices ? (
          <VoiceOffer voices={view.voices} />
        ) : (
          <>
            <Button
              type="button"
              size="icon"
              className="speech-play"
              aria-label={label}
              onClick={() => speech.toggle()}
            >
              <svg className="speech-ring" viewBox="0 0 40 40" aria-hidden>
                <circle cx="20" cy="20" r="19" />
                <circle
                  cx="20"
                  cy="20"
                  r="19"
                  data-done
                  strokeDasharray={RING}
                  strokeDashoffset={RING * (1 - share)}
                />
              </svg>
              {status === "failed" ? (
                <RotateCcw />
              ) : status === "waiting" ? (
                <LoaderCircle data-activity="spin" />
              ) : live ? (
                <Pause fill="currentColor" />
              ) : (
                <Play fill="currentColor" />
              )}
            </Button>
            <button
              type="button"
              className="speech-text"
              aria-label={`Show where it is: ${reading.title}`}
              onClick={onShow}
            >
              <b>{reading.title}</b>
              <span data-problem={status === "failed" || undefined}>
                {told(view)}
              </span>
            </button>
            <span className="speech-keys">
              <IconButton
                label="Back a sentence"
                onClick={() => speech.skip(-1)}
              >
                <SkipBack />
              </IconButton>
              <IconButton
                label="On to the next sentence"
                onClick={() => speech.skip(1)}
              >
                <SkipForward />
              </IconButton>
              <DropdownMenu modal={false}>
                <DropdownMenuTrigger asChild>
                  <Button
                    variant="ghost"
                    className="speech-rate"
                    aria-label={`Speed, now ${rate}×`}
                  >
                    {rate}×
                  </Button>
                </DropdownMenuTrigger>
                <DropdownMenuContent align="end" side="top">
                  <DropdownMenuRadioGroup
                    value={String(rate)}
                    onValueChange={(value) => speech.rate(Number(value))}
                  >
                    {[...RATES].reverse().map((one) => (
                      <DropdownMenuRadioItem key={one} value={String(one)}>
                        {one === 1 ? "Normal speed" : `${one}×`}
                      </DropdownMenuRadioItem>
                    ))}
                  </DropdownMenuRadioGroup>
                  <DropdownMenuSeparator />
                  <DropdownMenuItem
                    onSelect={() =>
                      useUI.getState().set({
                        settings: true,
                        settingsPane: "Voice",
                        settingsHome: false,
                      })
                    }
                  >
                    <AudioLines /> Choose a voice…
                  </DropdownMenuItem>
                </DropdownMenuContent>
              </DropdownMenu>
            </span>
          </>
        )}
        <IconButton
          label={status === "voiceless" ? "Not now" : "Stop listening"}
          onClick={() => speech.stop()}
        >
          <X />
        </IconButton>
      </div>
    </div>
  );
}

/** The player over the message box: there while something is read, on every page. */
export function SpeechBar({ floating = false }: { floating?: boolean }) {
  const state = useSpeech();
  const navigate = useNavigate();
  const { reading, status } = state;
  // A voice's sample plays in Settings, without a player.
  if (!reading || reading.id.startsWith("sample:")) return null;
  return (
    <SpeechPlayer
      view={{ ...state, reading }}
      floating={floating}
      leaving={status === "off"}
      onShow={() => {
        speech.follow(false);
        speech.follow(true);
        const shown = document.querySelector(".spoken-marks, [data-speaking]");
        if (reading.path && !shown) void navigate(reading.path);
      }}
    />
  );
}
