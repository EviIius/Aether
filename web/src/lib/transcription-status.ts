import type { TranscriptionStatus } from "@/lib/api";

type Check = NonNullable<TranscriptionStatus["checks"]>[number];

/** What each of the engine's checks is, in plain words. */
const NAMES: Record<string, string> = {
  ffmpeg: "Audio converter",
  ffprobe: "Audio reader",
  whisper_cli: "Speech engine",
  model: "Speech model",
  vad_model: "Voice detection",
  glossary: "Glossary",
  inbox: "Incoming folder",
  done: "Finished folder",
  failed: "Failed folder",
  logs: "Log folder",
};
export function checkName(name: string) {
  return (
    NAMES[name] ??
    (name.charAt(0).toUpperCase() + name.slice(1)).replaceAll("_", " ")
  );
}

/** "…/ggml-large-v3-turbo.bin (1.62 GB)" → "large-v3-turbo" */
function modelName(check?: Check) {
  return check?.detail.match(/ggml-([\w.-]+?)\.bin\b/)?.[1];
}

/** One plain line about the engine: its model, voice detection and glossary. Never a
 * path: those stay under System diagnostics. */
export function transcriptionSummary(status: TranscriptionStatus) {
  const check = (name: string) =>
    status.checks?.find((item) => item.name === name);
  const model = check("model");
  const voice = check("vad_model");
  const terms = status.glossary_terms;
  return [
    model?.ok && `Whisper ${modelName(model) ?? "model installed"}`,
    voice && `voice detection ${voice.ok ? "on" : "off"}`,
    `${terms.toLocaleString()} glossary ${terms === 1 ? "term" : "terms"}`,
  ]
    .filter(Boolean)
    .join(" · ");
}
