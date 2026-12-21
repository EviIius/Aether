import { useEffect, useRef, useState } from "react";
import { LoaderCircle, Mic, Pause, Play, Square, Trash2 } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import {
  Tooltip,
  TooltipContent,
  TooltipTrigger,
} from "@/components/ui/tooltip";
import {
  forget,
  recover,
  unfinished,
  type Unfinished,
} from "@/lib/recording-store";
import {
  canRecord,
  clock,
  join,
  listen,
  liveWordsOn,
  micProblem,
  Recording,
  recordingName,
  speechService,
  transcribeClip,
} from "@/lib/dictation";

type Phase =
  | { kind: "idle" }
  | { kind: "live"; stop: () => void }
  | { kind: "recording"; recording: Recording }
  | { kind: "writing" };

/** The microphone in the composer: speak and the words land in the message box. Live as
 * you talk where the browser has a speech service; otherwise Aether records, and the Mac
 * writes the words when you tap again. */
export function DictateButton({
  value,
  onValue,
  transcriptionReady,
  disabled = false,
  preview,
}: {
  value: string;
  onValue: (next: string | ((current: string) => string)) => void;
  transcriptionReady: boolean;
  disabled?: boolean;
  /** /design only: show a state without the microphone. */
  preview?: Phase["kind"] | "unavailable";
}) {
  const [real, setPhase] = useState<Phase>({ kind: "idle" });
  const phase: Phase =
    preview === "live"
      ? { kind: "live", stop: () => {} }
      : preview === "writing"
        ? { kind: "writing" }
        : preview === "idle" || preview === "unavailable"
          ? { kind: "idle" }
          : real;
  const [level, setLevel] = useState(0);
  const [seconds, setSeconds] = useState(0);
  const base = useRef("");
  const live = preview
    ? preview === "live"
    : !!speechService() && liveWordsOn();
  const recordable = preview
    ? preview !== "unavailable"
    : canRecord() && transcriptionReady;
  const available = live || recordable;

  // The meter and the clock while recording.
  useEffect(() => {
    if (phase.kind !== "recording") return;
    let frame = 0;
    const tick = () => {
      setLevel(phase.recording.level());
      setSeconds(phase.recording.elapsed());
      frame = requestAnimationFrame(tick);
    };
    frame = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(frame);
  }, [phase]);

  // Leaving the chat stops listening, and drops a recording no one asked to keep.
  const latest = useRef(phase);
  latest.current = phase;
  useEffect(
    () => () => {
      const now = latest.current;
      if (now.kind === "live") now.stop();
      if (now.kind === "recording") now.recording.cancel();
    },
    [],
  );

  const record = async () => {
    const recording = new Recording();
    try {
      await recording.start();
    } catch (problem) {
      recording.cancel();
      toast.error(micProblem(problem));
      setPhase({ kind: "idle" });
      return;
    }
    setPhase({ kind: "recording", recording });
  };

  const start = async () => {
    base.current = value;
    if (!live) return record();
    const session = listen(
      (settled, hearing) => onValue(join(base.current, join(settled, hearing))),
      (problem) => {
        if (!problem) {
          setPhase({ kind: "idle" });
          return;
        }
        // The page keeps what was heard so far; a service that isn't there falls back to
        // the Mac writing the words.
        const missing =
          problem === "network" ||
          problem === "service-not-allowed" ||
          problem === "language-not-supported" ||
          problem === "unsupported";
        if (missing && recordable) {
          toast("Live words aren't available here.", {
            id: "dictation",
            description:
              "Aether is recording instead; your Mac writes the words when you tap stop.",
          });
          void record();
        } else {
          toast.error(
            problem === "not-allowed" || problem === "audio-capture"
              ? micProblem(
                  new DOMException(
                    "",
                    problem === "not-allowed"
                      ? "NotAllowedError"
                      : "NotFoundError",
                  ),
                )
              : "Dictation stopped. Try again.",
            { id: "dictation" },
          );
          setPhase({ kind: "idle" });
        }
      },
    );
    setPhase({ kind: "live", stop: session.stop });
  };

  const finish = async () => {
    if (phase.kind === "live") {
      phase.stop();
      return;
    }
    if (phase.kind !== "recording") return;
    const audio = await phase.recording.stop();
    if (phase.recording.elapsed() < 0.6 || !audio.size) {
      setPhase({ kind: "idle" });
      return;
    }
    setPhase({ kind: "writing" });
    try {
      const words = await transcribeClip(audio, phase.recording.format.ext);
      if (words) onValue((current) => join(current, words));
      else toast("No words were heard.", { id: "dictation" });
    } catch (problem) {
      toast.error(
        problem instanceof Error
          ? problem.message
          : "The words couldn't be written.",
        { id: "dictation" },
      );
    } finally {
      setPhase({ kind: "idle" });
    }
  };

  const active =
    phase.kind === "live" ||
    phase.kind === "recording" ||
    preview === "recording";
  const kind = preview === "recording" ? "recording" : phase.kind;
  const shownSeconds = preview === "recording" ? 7 : seconds;
  const label =
    phase.kind === "writing"
      ? "Writing your words…"
      : active
        ? "Stop dictation"
        : "Dictate";
  const hint = !available
    ? canRecord()
      ? "Dictation needs the transcription engine on your Mac"
      : "Dictation needs the microphone, over https"
    : phase.kind === "writing"
      ? "Your Mac is writing the words"
      : active
        ? kind === "recording"
          ? `Recording · ${clock(shownSeconds)} · tap to write it out`
          : "Listening · tap to stop"
        : live
          ? "Dictate · words appear as you talk"
          : "Dictate · your Mac writes the words when you stop";

  return (
    <Tooltip>
      <TooltipTrigger asChild>
        <span className="composer-dictate-wrap">
          <Button
            type="button"
            size="icon"
            variant="ghost"
            className="composer-dictate"
            data-state={kind}
            aria-label={label}
            aria-pressed={active}
            disabled={
              (!available && !active) || phase.kind === "writing" || disabled
            }
            style={
              {
                "--level": (preview === "recording" ? 0.5 : level).toFixed(2),
              } as React.CSSProperties
            }
            onClick={() => {
              if (preview) return;
              void (active ? finish() : start());
            }}
            onKeyDown={(event) => {
              if (event.key === "Escape" && active) {
                event.preventDefault();
                if (phase.kind === "live") phase.stop();
                if (phase.kind === "recording") phase.recording.cancel();
                setPhase({ kind: "idle" });
              }
            }}
          >
            {phase.kind === "writing" ? (
              <LoaderCircle className="animate-spin" />
            ) : active ? (
              <Square className="composer-dictate-stop" />
            ) : (
              <Mic />
            )}
          </Button>
          {kind === "recording" && (
            <span className="composer-dictate-clock" aria-hidden>
              {clock(shownSeconds)}
            </span>
          )}
        </span>
      </TooltipTrigger>
      <TooltipContent>{hint}</TooltipContent>
    </Tooltip>
  );
}

/** Recording a meeting from this phone or computer: it records until you stop, keeps the
 * screen awake, then attaches the recording so the Mac transcribes it like any other. */
export function MeetingRecorder({
  onDone,
  onClose,
  preview,
}: {
  /** The recording, and the id it's kept under in this browser until its upload is seen. */
  onDone: (file: File, kept?: string) => void;
  onClose: () => void;
  /** /design only: show a state without the microphone. */
  preview?: "starting" | "recording" | "paused" | "problem";
}) {
  const [recording, setRecording] = useState<Recording | null>(null);
  const [paused, setPaused] = useState(preview === "paused");
  const [seconds, setSeconds] = useState(preview ? 754 : 0);
  const [bars, setBars] = useState<number[]>(() =>
    Array.from({ length: 24 }, (_, i) =>
      preview ? 0.25 + 0.6 * Math.abs(Math.sin(i * 0.7)) : 0,
    ),
  );
  const [problem, setProblem] = useState(
    preview === "problem"
      ? "Aether isn't allowed to use the microphone. Allow it for this site in your browser's settings."
      : "",
  );
  const started = useRef(false);
  const shown = !!recording || preview === "recording" || preview === "paused";

  useEffect(() => {
    if (started.current || preview) return;
    started.current = true;
    const next = new Recording();
    next.start(recordingName("Meeting", next.format.ext)).then(
      () => setRecording(next),
      (failure: unknown) => {
        next.cancel();
        setProblem(micProblem(failure));
      },
    );
  }, [preview]);

  useEffect(() => {
    if (!recording) return;
    let frame = 0;
    let last = 0;
    const tick = (now: number) => {
      setSeconds(recording.elapsed());
      if (now - last > 90) {
        last = now;
        const level = recording.level();
        setBars((old) => [...old.slice(1), level]);
      }
      frame = requestAnimationFrame(tick);
    };
    frame = requestAnimationFrame(tick);
    const warn = (event: BeforeUnloadEvent) => event.preventDefault();
    window.addEventListener("beforeunload", warn);
    return () => {
      cancelAnimationFrame(frame);
      window.removeEventListener("beforeunload", warn);
    };
  }, [recording]);

  useEffect(() => () => recording?.cancel(), [recording]);

  const stop = async () => {
    if (!recording) return;
    const audio = await recording.stop();
    setRecording(null);
    if (!audio.size) {
      toast.error("Nothing was recorded.");
      onClose();
      return;
    }
    const name = recordingName("Meeting", recording.format.ext);
    recording.keeper?.hand(name);
    onDone(new File([audio], name, { type: audio.type }), recording.keeper?.id);
    onClose();
  };

  const discard = () => {
    if (
      seconds > 10 &&
      !window.confirm("Discard this recording? It can't be brought back.")
    )
      return;
    recording?.cancel();
    setRecording(null);
    onClose();
  };

  if (problem)
    return (
      <div className="meeting-bar" data-state="problem" role="alert">
        <Mic className="size-4 shrink-0 text-danger" aria-hidden />
        <span className="meeting-bar-text">{problem}</span>
        <Button type="button" variant="ghost" size="sm" onClick={onClose}>
          Close
        </Button>
      </div>
    );

  return (
    <div
      className="meeting-bar"
      data-state={!shown ? "starting" : paused ? "paused" : "recording"}
      role="group"
      aria-label="Recording a meeting"
    >
      <span className="meeting-bar-dot" aria-hidden />
      <span className="meeting-bar-text">
        <b>{!shown ? "Starting…" : paused ? "Paused" : "Recording"}</b>
        <span className="tabular-nums" aria-live="off">
          {clock(seconds)}
        </span>
      </span>
      <span className="meeting-bar-wave" aria-hidden>
        {bars.map((value, i) => (
          <i key={i} style={{ transform: `scaleY(${0.12 + value * 0.88})` }} />
        ))}
      </span>
      <span className="meeting-bar-actions">
        <Button
          type="button"
          size="icon"
          variant="ghost"
          aria-label="Discard the recording"
          onClick={discard}
        >
          <Trash2 />
        </Button>
        <Button
          type="button"
          size="icon"
          variant="ghost"
          disabled={!shown}
          aria-label={paused ? "Resume recording" : "Pause recording"}
          onClick={() => {
            if (!recording) return;
            if (paused) recording.resume();
            else recording.pause();
            setPaused(!paused);
          }}
        >
          {paused ? <Play /> : <Pause />}
        </Button>
        <Button
          type="button"
          size="sm"
          className="meeting-bar-stop"
          disabled={!shown}
          onClick={() => void stop()}
        >
          <Square aria-hidden /> Stop{" "}
          <span className="max-sm:sr-only">and transcribe</span>
        </Button>
      </span>
      <span className="meeting-bar-hint">
        Keep Aether open while you record. The recording is transcribed on your
        Mac.
      </span>
    </div>
  );
}

/** A meeting recording the page closed on: kept in this browser piece by piece, so it can
 * still be attached (everything up to the last few seconds) or let go. */
export function UnfinishedRecordings({
  onAttach,
  preview,
}: {
  onAttach: (file: File, kept: string) => void;
  /** /design only. */
  preview?: Unfinished[];
}) {
  const [rows, setRows] = useState<Unfinished[]>(preview ?? []);
  useEffect(() => {
    if (preview) return;
    let live = true;
    void unfinished().then((found) => {
      // One that was handed to the upload a moment ago is still on its way.
      const now = Date.now();
      if (live)
        setRows(
          found.filter((row) => !row.handed || now - row.handed > 2 * 60_000),
        );
    });
    return () => {
      live = false;
    };
  }, [preview]);
  if (!rows.length) return null;
  return (
    <>
      {rows.map((row) => {
        const when = new Date(row.started || row.updated);
        return (
          <div
            key={row.id}
            className="meeting-bar"
            data-state="recovered"
            role="group"
            aria-label="Unfinished meeting recording"
          >
            <Mic className="size-4 shrink-0 text-danger" aria-hidden />
            <span className="meeting-bar-text">
              <b>
                {row.handed
                  ? "A meeting recording may not have finished uploading"
                  : "A meeting recording wasn't finished"}
              </b>
            </span>
            <span className="meeting-bar-actions">
              <Button
                type="button"
                variant="ghost"
                size="sm"
                onClick={() => {
                  if (
                    !preview &&
                    !window.confirm(
                      "Discard this recording? It can't be brought back.",
                    )
                  )
                    return;
                  void forget(row.id);
                  setRows((old) => old.filter((item) => item.id !== row.id));
                }}
              >
                Discard
              </Button>
              <Button
                type="button"
                size="sm"
                className="meeting-bar-stop"
                onClick={async () => {
                  if (preview) return;
                  const file = await recover(row);
                  setRows((old) => old.filter((item) => item.id !== row.id));
                  if (!file) {
                    toast.error("The recording couldn't be read back.");
                    void forget(row.id);
                    return;
                  }
                  onAttach(file, row.id);
                }}
              >
                Attach
              </Button>
            </span>
            <span className="meeting-bar-hint">
              {clock(row.seconds)} recorded, from{" "}
              {when.toLocaleString(undefined, {
                weekday: "short",
                hour: "numeric",
                minute: "2-digit",
              })}
              . Kept in this browser; everything up to the last few seconds is
              there.
            </span>
          </div>
        );
      })}
    </>
  );
}
