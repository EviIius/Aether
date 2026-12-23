import { useRef } from "react";
import { Dialog } from "radix-ui";
import {
  AudioLines,
  ChevronDown,
  Keyboard,
  Mic,
  MicOff,
  RotateCcw,
  X,
} from "lucide-react";
import { IconButton } from "@/components/app/IconButton";
import { Button } from "@/components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuRadioGroup,
  DropdownMenuRadioItem,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { useSpeech, type Voices } from "@/lib/speech/player";
import { talk, useTalk } from "@/lib/talk/talk";
import { Captions } from "./Captions";
import { Ring } from "./Ring";
import { ringLook, stateWords, type TalkShown } from "./words";

/** The voices worth hearing one after the other: the best, or the first few there are. */
function few(voices: Voices | null) {
  const all = voices?.voices ?? [];
  const best = all.filter((one) => one.group === "best");
  return (best.length ? best : all).slice(0, 10);
}

function VoiceMenu({ voices }: { voices: Voices | null }) {
  const offered = few(voices);
  const chosen = voices?.voices?.find((one) => one.id === voices.voice);
  if (!chosen || !offered.length) return null;
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <Button
          type="button"
          variant="ghost"
          className="convo-voice"
          aria-label={`Voice, now ${chosen.name}`}
        >
          <AudioLines aria-hidden />
          {chosen.name}
          <ChevronDown aria-hidden />
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end" className="convo-voices">
        <DropdownMenuRadioGroup
          value={chosen.id}
          onValueChange={(id) =>
            talk.voice(id, offered.find((one) => one.id === id)?.name ?? "")
          }
        >
          {offered.map((one) => (
            <DropdownMenuRadioItem key={one.id} value={one.id}>
              <span className="convo-voice-row">
                <b>{one.name}</b>
                <span>{one.about}</span>
              </span>
            </DropdownMenuRadioItem>
          ))}
        </DropdownMenuRadioGroup>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}

/** The conversation over the whole screen, drawn from what it's given (also on /design). */
export function TalkScreen({
  view,
  voices,
  onSmall,
  onType,
}: {
  view: TalkShown;
  voices: Voices | null;
  onSmall: () => void;
  onType: () => void;
}) {
  const { phase, muted, said, told, problem } = view;
  const latest = useRef(view);
  latest.current = view;
  const halted = phase === "failed" || phase === "asleep";
  const words = stateWords(view);
  return (
    <div
      className="convo-screen"
      data-phase={phase}
      data-empty={(!said && !told.length) || undefined}
      data-muted={muted || undefined}
    >
      <header className="convo-top">
        <IconButton label="Show the chat" onClick={onSmall}>
          <ChevronDown />
        </IconButton>
        <VoiceMenu voices={voices} />
      </header>
      <Captions said={said} told={told} place={view.place} />
      <div className="convo-stage">
        <button
          type="button"
          className="convo-ring-button"
          aria-label={
            halted
              ? "Go on talking"
              : phase === "speaking" || phase === "thinking"
                ? "Break in"
                : words
          }
          onClick={() => talk.tap()}
        >
          <Ring size={240} look={() => ringLook(latest.current)} />
        </button>
        <p className="convo-state" role="status">
          <span key={words}>{words}</span>
        </p>
      </div>
      <p className="convo-problem" role={problem ? "alert" : undefined}>
        {problem}
      </p>
      <footer className="convo-keys">
        <Button
          type="button"
          size="icon"
          variant="ghost"
          className="convo-key"
          aria-label="Type instead"
          onClick={onType}
        >
          <Keyboard />
        </Button>
        {halted ? (
          <Button
            type="button"
            size="icon"
            className="convo-key"
            data-main
            aria-label={phase === "failed" ? "Try again" : "Go on"}
            onClick={() => talk.tap()}
          >
            {phase === "failed" ? <RotateCcw /> : <Mic />}
          </Button>
        ) : (
          <Button
            type="button"
            size="icon"
            variant="ghost"
            className="convo-key"
            data-main
            data-off={muted || undefined}
            aria-pressed={muted}
            aria-label="Mute"
            disabled={phase === "starting"}
            onClick={() => talk.mute(!muted)}
          >
            <span key={String(muted)} data-slot="convo-icon">
              {muted ? <MicOff /> : <Mic />}
            </span>
          </Button>
        )}
        <Button
          type="button"
          size="icon"
          variant="ghost"
          className="convo-key"
          aria-label="End the talk"
          onClick={() => talk.stop()}
        >
          <X />
        </Button>
      </footer>
    </div>
  );
}

/** What the store shows; while it closes, what it showed last. */
export function useShown(): TalkShown {
  const state = useTalk();
  const last = useRef(state);
  if (state.phase !== "off") last.current = state;
  return { ...last.current, sound: talk.sound, place: talk.place };
}

export function TalkView() {
  const open = useTalk((state) => state.phase !== "off" && state.large);
  const view = useShown();
  const voices = useSpeech((state) => state.voices);
  const typing = useRef(false);
  return (
    <Dialog.Root open={open} onOpenChange={(now) => !now && talk.size(false)}>
      <Dialog.Portal>
        <Dialog.Content
          className="convo-view"
          data-slot="convo-view"
          aria-describedby={undefined}
          onOpenAutoFocus={(event) => event.preventDefault()}
          onCloseAutoFocus={(event) => {
            event.preventDefault();
            if (!typing.current) return;
            typing.current = false;
            document
              .querySelector<HTMLTextAreaElement>(".composer textarea")
              ?.focus();
          }}
        >
          <Dialog.Title className="sr-only">Talking with Aether</Dialog.Title>
          <TalkScreen
            view={view}
            voices={voices}
            onSmall={() => talk.size(false)}
            onType={() => {
              typing.current = true;
              talk.size(false);
            }}
          />
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
