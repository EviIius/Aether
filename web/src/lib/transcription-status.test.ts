import { describe, expect, it } from "vitest";
import { checkName, transcriptionSummary } from "./transcription-status";

const check = (name: string, detail: string, ok = true) => ({
  name,
  ok,
  detail,
  blocking: true,
});
const status = (checks: ReturnType<typeof check>[], glossary_terms = 8) => ({
  configured: true,
  ready: checks.every((item) => item.ok),
  version: "0.1.0",
  checks,
  glossary_terms,
});

describe("the Transcription card's one line", () => {
  it("names the model, voice detection and glossary, never a path", () => {
    const line = transcriptionSummary(
      status([
        check("ffmpeg", "/opt/tools/ffmpeg (ffmpeg version 9)"),
        check("model", "/data/models/ggml-large-v3-turbo.bin (1.62 GB)"),
        check("vad_model", "/data/models/ggml-silero-v6.2.0.bin"),
      ]),
    );
    expect(line).toBe(
      "Whisper large-v3-turbo · voice detection on · 8 glossary terms",
    );
    expect(line).not.toContain("/");
  });
  it("leaves out a missing model and says when voice detection is off", () => {
    expect(
      transcriptionSummary(
        status(
          [
            check("model", "not found: /data/ggml-large-v3.bin", false),
            check("vad_model", "not found", false),
          ],
          1,
        ),
      ),
    ).toBe("voice detection off · 1 glossary term");
  });
  it("copes with a model file it can't name, and checks it doesn't know", () => {
    expect(transcriptionSummary(status([check("model", "custom")]))).toBe(
      "Whisper model installed · 8 glossary terms",
    );
    expect(checkName("whisper_cli")).toBe("Speech engine");
    expect(checkName("disk_space")).toBe("Disk space");
  });
});
