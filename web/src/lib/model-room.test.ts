import { describe, expect, it } from "vitest";
import { blockedByLoadedModel } from "./model-room";

describe("image refusals caused by a loaded chat model", () => {
  it("recognizes both server messages and nothing else", () => {
    expect(
      blockedByLoadedModel(
        "A loaded model combination is not qualified for images. Open Settings → Models and eject other chat or unknown models, or retry after they expire.",
      ),
    ).toBe(true);
    expect(
      blockedByLoadedModel(
        "Photo editing needs an empty model slot or the tested 32K chat profile. Open Settings → Models to eject other chat or unknown models, or retry after they expire.",
      ),
    ).toBe(true);
    expect(
      blockedByLoadedModel("Free at least 128 MB before retrying this image."),
    ).toBe(false);
    expect(blockedByLoadedModel(null)).toBe(false);
  });
});
