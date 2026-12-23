import { useEffect, useRef, useState } from "react";
import { Maximize2, Mic, MicOff, X } from "lucide-react";
import { IconButton } from "@/components/app/IconButton";
import { talk, useTalk } from "@/lib/talk/talk";
import { Ring } from "./Ring";
import { useShown } from "./TalkView";
import { hint, ringLook, stateWords, type TalkShown } from "./words";

/** What's being said or was, for the bar's second line. */
function useLine({ phase, said, told, place, problem }: TalkShown) {
  const [at, setAt] = useState(0);
  const latest = useRef(place);
  latest.current = place;
  const speaking = phase === "speaking";
  useEffect(() => {
    setAt(0);
  }, [said]);
  useEffect(() => {
    if (!speaking) return;
    const look = () => {
      const now = latest.current();
      if (now) setAt(now.sentence);
    };
    look();
    const timer = setInterval(look, 150);
    return () => clearInterval(timer);
  }, [speaking]);
  if (problem) return problem;
  if (speaking) return told[at]?.text ?? "";
  return phase === "thinking" ? said : "";
}

/** The conversation as a bar over the message box, while the chat is on the screen. */
export function TalkBarCard({
  view,
  floating = false,
  leaving = false,
}: {
  view: TalkShown;
  floating?: boolean;
  leaving?: boolean;
}) {
  const { phase, muted, problem } = view;
  const latest = useRef(view);
  latest.current = view;
  const line = useLine(view);
  const words = stateWords(view);
  const halted = phase === "failed" || phase === "asleep";
  return (
    <div
      className="convo-bar"
      data-phase={phase}
      data-floating={floating || undefined}
      data-leaving={leaving || undefined}
      role="region"
      aria-label="Talking with Aether"
      inert={leaving}
    >
      <button
        type="button"
        className="convo-bar-ring"
        aria-label={
          halted
            ? "Go on talking"
            : phase === "speaking" || phase === "thinking"
              ? "Break in"
              : words
        }
        onClick={() => talk.tap()}
      >
        <Ring size={72} look={() => ringLook(latest.current)} />
      </button>
      <div className="convo-bar-text">
        <b role="status">
          <span key={words}>{words}</span>
        </b>
        <span
          className="convo-bar-line"
          data-problem={!!problem || undefined}
          key={line}
        >
          {line || hint(view)}
        </span>
      </div>
      <IconButton
        label={muted ? "Turn the microphone on" : "Mute"}
        aria-pressed={muted}
        data-off={muted || undefined}
        disabled={halted || phase === "starting"}
        onClick={() => talk.mute(!muted)}
      >
        {muted ? <MicOff /> : <Mic />}
      </IconButton>
      <IconButton label="Whole screen" onClick={() => talk.size(true)}>
        <Maximize2 />
      </IconButton>
      <IconButton label="End the talk" onClick={() => talk.stop()}>
        <X />
      </IconButton>
    </div>
  );
}

export function TalkBar({ floating = false }: { floating?: boolean }) {
  const open = useTalk((state) => state.phase !== "off" && !state.large);
  const [shown, setShown] = useState(open);
  const view = useShown();
  useEffect(() => {
    if (open) {
      setShown(true);
      return;
    }
    const timer = setTimeout(() => setShown(false), 220);
    return () => clearTimeout(timer);
  }, [open]);
  if (!open && !shown) return null;
  return <TalkBarCard view={view} floating={floating} leaving={!open} />;
}
