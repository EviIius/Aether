import { api } from "./api";
import { Keeper } from "./recording-store";
import { speech } from "./speech/player";

/** Speaking instead of typing, and recording meetings, from any browser.
 *
 * Live words come from the browser's own speech service where it has one (Safari: Apple;
 * Chrome and Edge: Google), the way phone keyboards dictate. Where it has none, or when the
 * person turns live words off, Aether records the audio and the Mac writes the words with
 * its own transcription when they stop. Meetings are always recorded and transcribed on the
 * Mac. */

type Recognition = {
  lang: string;
  continuous: boolean;
  interimResults: boolean;
  onresult:
    | ((event: {
        resultIndex: number;
        results: ArrayLike<
          ArrayLike<{ transcript: string }> & { isFinal: boolean }
        >;
      }) => void)
    | null;
  onerror: ((event: { error: string }) => void) | null;
  onend: (() => void) | null;
  start(): void;
  stop(): void;
  abort(): void;
};

type RecognitionClass = new () => Recognition;

/** What gives way before the microphone is used for something else: a conversation. */
export const givesWay = new Set<() => void>();
/** Nothing is read aloud into it, and nothing else listens. */
function alone() {
  speech.pause();
  givesWay.forEach((stop) => stop());
}

const LIVE = "aether-dictation-live";

/** Whether live words are on for this device (on unless turned off in Settings). */
export function liveWordsOn() {
  try {
    return localStorage.getItem(LIVE) !== "off";
  } catch {
    return true;
  }
}

export function setLiveWords(on: boolean) {
  try {
    if (on) localStorage.removeItem(LIVE);
    else localStorage.setItem(LIVE, "off");
  } catch {
    // Private windows can refuse storage; the default stays.
  }
}

/** The browser's speech service, if it has one. */
export function speechService(): RecognitionClass | null {
  const scope = globalThis as unknown as {
    SpeechRecognition?: RecognitionClass;
    webkitSpeechRecognition?: RecognitionClass;
  };
  return scope.SpeechRecognition ?? scope.webkitSpeechRecognition ?? null;
}

/** Whether this browser can record from the microphone at all (it needs https or localhost). */
export function canRecord() {
  return (
    typeof MediaRecorder !== "undefined" &&
    !!navigator.mediaDevices?.getUserMedia &&
    window.isSecureContext
  );
}

/** The recording format this browser writes, and the file ending Aether's transcription
 * expects for it: Safari writes MP4 audio, Chrome and Firefox write WebM. */
export function recordingFormat(): { mime: string; ext: string } {
  const options: [string, string][] = [
    ["audio/webm;codecs=opus", ".webm"],
    ["audio/mp4;codecs=mp4a.40.2", ".m4a"],
    ["audio/mp4", ".m4a"],
    ["audio/webm", ".webm"],
    ["audio/ogg;codecs=opus", ".ogg"],
  ];
  for (const [mime, ext] of options)
    if (
      typeof MediaRecorder !== "undefined" &&
      MediaRecorder.isTypeSupported?.(mime)
    )
      return { mime, ext };
  return { mime: "", ext: ".webm" };
}

/** Why the microphone couldn't start, in words for the person. */
export function micProblem(problem: unknown): string {
  const name = problem instanceof DOMException ? problem.name : "";
  if (name === "NotAllowedError" || name === "SecurityError")
    return "Aether isn't allowed to use the microphone. Allow it for this site in your browser's settings.";
  if (name === "NotFoundError" || name === "OverconstrainedError")
    return "No microphone was found.";
  if (name === "NotReadableError")
    return "Another app is using the microphone.";
  if (!window.isSecureContext)
    return "The microphone works only over https. Open Aether at its https address.";
  return "The microphone couldn't start.";
}

/** A microphone recording: pause and resume, a level for the meter, and the screen kept
 * awake while it runs (a phone that locks would stop the recording). */
export class Recording {
  private recorder: MediaRecorder | null = null;
  private stream: MediaStream | null = null;
  private chunks: Blob[] = [];
  private context: AudioContext | null = null;
  private analyser: AnalyserNode | null = null;
  private samples: Uint8Array<ArrayBuffer> | null = null;
  private lock: { release(): Promise<void> } | null = null;
  private started = 0;
  private pausedAt = 0;
  private pausedFor = 0;
  readonly format = recordingFormat();
  /** Where the pieces are kept as they arrive, when the recording is worth keeping. */
  keeper: Keeper | null = null;

  /** `keep` names a recording to keep in the browser while it runs (meetings). */
  async start(keep?: string) {
    alone();
    this.stream = await navigator.mediaDevices.getUserMedia({
      audio: {
        echoCancellation: true,
        noiseSuppression: true,
        autoGainControl: true,
      },
    });
    this.recorder = new MediaRecorder(
      this.stream,
      this.format.mime ? { mimeType: this.format.mime } : undefined,
    );
    if (keep)
      this.keeper = new Keeper(
        keep,
        (this.recorder.mimeType || this.format.mime || "audio/webm").split(
          ";",
        )[0]!,
      );
    this.recorder.ondataavailable = (event) => {
      if (!event.data.size) return;
      this.chunks.push(event.data);
      this.keeper?.add(event.data, this.elapsed());
    };
    // Small pieces as it goes, so a long meeting doesn't wait on one huge buffer.
    this.recorder.start(4000);
    this.started = performance.now();
    try {
      const Context =
        window.AudioContext ??
        (window as unknown as { webkitAudioContext?: typeof AudioContext })
          .webkitAudioContext;
      if (Context) {
        this.context = new Context();
        const source = this.context.createMediaStreamSource(this.stream);
        this.analyser = this.context.createAnalyser();
        this.analyser.fftSize = 512;
        source.connect(this.analyser);
        this.samples = new Uint8Array(this.analyser.fftSize);
      }
    } catch {
      // The meter is a nicety; recording goes on without it.
    }
    await this.keepAwake();
    document.addEventListener("visibilitychange", this.wake);
  }

  /** The browser drops the wake lock when the page is hidden; take it again on return. */
  private wake = () => {
    if (document.visibilityState === "visible" && this.recorder)
      void this.keepAwake();
  };

  private async keepAwake() {
    try {
      const wakeLock = (
        navigator as unknown as {
          wakeLock?: {
            request(kind: "screen"): Promise<{ release(): Promise<void> }>;
          };
        }
      ).wakeLock;
      this.lock = (await wakeLock?.request("screen")) ?? null;
    } catch {
      this.lock = null;
    }
  }

  get paused() {
    return this.recorder?.state === "paused";
  }

  pause() {
    if (this.recorder?.state !== "recording") return;
    this.recorder.pause();
    this.pausedAt = performance.now();
  }

  resume() {
    if (this.recorder?.state !== "paused") return;
    this.recorder.resume();
    this.pausedFor += performance.now() - this.pausedAt;
  }

  /** Seconds recorded, not counting pauses. */
  elapsed() {
    if (!this.started) return 0;
    const end = this.paused ? this.pausedAt : performance.now();
    return Math.max(0, (end - this.started - this.pausedFor) / 1000);
  }

  /** 0 to 1: how loud the microphone is right now. */
  level() {
    if (!this.analyser || !this.samples || this.paused) return 0;
    this.analyser.getByteTimeDomainData(this.samples);
    let peak = 0;
    for (const sample of this.samples)
      peak = Math.max(peak, Math.abs(sample - 128));
    return Math.min(1, peak / 64);
  }

  /** Stop and hand back the audio. */
  async stop(): Promise<Blob> {
    const recorder = this.recorder;
    if (!recorder) return new Blob();
    const done = new Promise<void>((resolve) => {
      recorder.onstop = () => resolve();
    });
    if (recorder.state !== "inactive") recorder.stop();
    await done;
    const type = recorder.mimeType || this.format.mime || "audio/webm";
    this.release();
    return new Blob(this.chunks, { type: type.split(";")[0] });
  }

  /** Stop without keeping anything. */
  cancel() {
    void this.keeper?.forget();
    this.keeper = null;
    try {
      if (this.recorder && this.recorder.state !== "inactive")
        this.recorder.stop();
    } catch {
      // Already stopped.
    }
    this.chunks = [];
    this.release();
  }

  private release() {
    document.removeEventListener("visibilitychange", this.wake);
    this.stream?.getTracks().forEach((track) => track.stop());
    void this.context?.close().catch(() => undefined);
    void this.lock?.release().catch(() => undefined);
    this.recorder = null;
    this.stream = null;
    this.context = null;
    this.analyser = null;
    this.lock = null;
  }
}

/** A recording's file name: "Meeting 2026-12-16 14.05.webm". */
export function recordingName(kind: "Meeting" | "Dictation", ext: string) {
  const at = new Date();
  const pad = (value: number) => String(value).padStart(2, "0");
  return `${kind} ${at.getFullYear()}-${pad(at.getMonth() + 1)}-${pad(at.getDate())} ${pad(at.getHours())}.${pad(at.getMinutes())}${ext}`;
}

type Uploaded = {
  id: string;
  transcript?: { status: string; error?: { message?: string } | null } | null;
};

/** Words from a short recording, written by the Mac's transcription: the clip goes up as a
 * recording, Aether transcribes it, and the clip is removed once the words are back. */
export async function transcribeClip(
  audio: Blob,
  ext: string,
  signal?: AbortSignal,
): Promise<string> {
  const form = new FormData();
  form.append(
    "file",
    new File([audio], recordingName("Dictation", ext), { type: audio.type }),
  );
  const uploaded = await api<Uploaded>("/attachments", form);
  try {
    // The transcription's own events say when the words are ready (no polling).
    await new Promise<void>((resolve, reject) => {
      const source = new EventSource(`/api/attachments/${uploaded.id}/events`);
      const end = (problem?: Error) => {
        source.close();
        signal?.removeEventListener("abort", abort);
        if (problem) reject(problem);
        else resolve();
      };
      const abort = () => end(new DOMException("Stopped", "AbortError"));
      signal?.addEventListener("abort", abort, { once: true });
      source.addEventListener("transcription.done", () => end());
      const failed = (event: MessageEvent<string>) => {
        let message = "The words couldn't be written.";
        try {
          const data = JSON.parse(event.data) as { attachment?: Uploaded };
          message = data.attachment?.transcript?.error?.message ?? message;
        } catch {
          // Keep the plain message.
        }
        end(new Error(message));
      };
      source.addEventListener("transcription.failed", failed);
      source.addEventListener("transcription.cancelled", failed);
      source.onerror = () => {
        if (source.readyState === EventSource.CLOSED)
          end(new Error("Lost the connection to your Mac."));
      };
    });
    const transcript = await api<{ text: string }>(
      `/attachments/${uploaded.id}/transcript`,
    );
    return transcript.text.replace(/\s+/g, " ").trim();
  } finally {
    void api(`/attachments/${uploaded.id}`, undefined, "DELETE").catch(
      () => undefined,
    );
  }
}

/** Live words from the browser's speech service. `onWords` gets what's settled and what's
 * still being heard; `onEnd` runs when it stops (with a reason if it failed). Phones stop
 * listening after a pause, so this starts it again until `stop()` is called. */
export function listen(
  onWords: (settled: string, hearing: string) => void,
  onEnd: (problem?: string) => void,
) {
  const Service = speechService();
  if (!Service) {
    onEnd("unsupported");
    return { stop() {} };
  }
  alone();
  let settled = "";
  let stopped = false;
  let failed: string | undefined;
  let current: Recognition | null = null;
  const begin = () => {
    const recognition = new Service();
    current = recognition;
    recognition.lang = navigator.language || "en-US";
    recognition.continuous = true;
    recognition.interimResults = true;
    let base = settled;
    recognition.onresult = (event) => {
      let done = "";
      let hearing = "";
      for (let i = 0; i < event.results.length; i++) {
        const result = event.results[i]!;
        const words = result[0]?.transcript ?? "";
        if (result.isFinal) done += words;
        else hearing += words;
      }
      settled = join(base, done);
      onWords(settled, hearing.trim());
    };
    recognition.onerror = (event) => {
      if (event.error === "no-speech" || event.error === "aborted") return;
      failed = event.error;
      stopped = true;
    };
    recognition.onend = () => {
      base = settled;
      if (!stopped) {
        try {
          begin();
          return;
        } catch {
          // Fall through to ending.
        }
      }
      onEnd(failed);
    };
    recognition.start();
  };
  try {
    begin();
  } catch {
    onEnd("unsupported");
  }
  return {
    stop() {
      stopped = true;
      current?.stop();
    },
  };
}

/** Two stretches of speech joined with one space. */
export function join(before: string, after: string) {
  const a = before.trimEnd();
  const b = after.trim();
  if (!a) return b;
  if (!b) return a;
  return `${a} ${b}`;
}

/** Elapsed seconds as "4:05" or "1:02:09". */
export function clock(seconds: number) {
  const s = Math.floor(seconds);
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  const rest = String(s % 60).padStart(2, "0");
  return h ? `${h}:${String(m).padStart(2, "0")}:${rest}` : `${m}:${rest}`;
}
