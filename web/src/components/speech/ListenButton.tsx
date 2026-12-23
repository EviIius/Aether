import { Volume2 } from "lucide-react";
import { IconButton } from "@/components/app/IconButton";
import type { Passage } from "@/lib/speech/passages";
import { speech, useSpeech, type Reading } from "@/lib/speech/player";

/** Four bars that move while the voice speaks. */
export function VoiceBars({ live }: { live: boolean }) {
  return (
    <span className="voice-bars" data-live={live || undefined} aria-hidden>
      <i />
      <i />
      <i />
      <i />
    </span>
  );
}

type Listened = {
  id: Reading["id"];
  /** Asked for when it's tapped. */
  title: () => string;
  path?: string;
  /** What to read, from the page as it is then. */
  what: (button: HTMLElement) => Passage[];
};

/** Whether something is read just now, and the tap that reads or pauses it. */
export function useListen({ id, title, path, what }: Listened) {
  const can = useSpeech((state) => state.can);
  const status = useSpeech((state) =>
    state.reading?.id === id ? state.status : "off",
  );
  const on = status !== "off";
  const live = status === "playing" || status === "waiting";
  return {
    /** Without a voice, and none to be had, nothing offers to read. */
    can,
    on,
    label: !on ? "Listen" : live ? "Pause" : "Go on listening",
    icon: on ? <VoiceBars live={status === "playing"} /> : <Volume2 />,
    tap: (button: HTMLElement) => {
      if (on) return speech.toggle();
      const passages = what(button);
      if (passages.length) speech.read({ id, title: title(), path }, passages);
    },
  };
}

/** Reads something aloud, and pauses it. */
export function ListenButton(props: Listened) {
  const { can, on, label, icon, tap } = useListen(props);
  if (!can) return null;
  return (
    <IconButton
      label={label}
      data-listening={on || undefined}
      onClick={(event) => tap(event.currentTarget)}
    >
      {icon}
    </IconButton>
  );
}
