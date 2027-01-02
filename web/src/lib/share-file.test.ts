import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { fetchFile, shareFile, sharesFiles } from "./share-file";

const phone = (coarse: boolean, canShare?: () => boolean) => {
  vi.stubGlobal("window", { matchMedia: () => ({ matches: coarse }) });
  vi.stubGlobal("navigator", { canShare, share: vi.fn() });
};
const answers = vi.fn();
beforeEach(() => {
  answers.mockImplementation(async () => new Response("photo"));
  vi.stubGlobal("fetch", answers);
});
afterEach(() => {
  vi.unstubAllGlobals();
  answers.mockReset();
});

it("has the phone's own sheet only where there is one that takes the file", () => {
  phone(true, () => true);
  expect(sharesFiles("image/jpeg")).toBe(true);
  phone(true, () => false);
  expect(sharesFiles("application/pdf")).toBe(false);
  phone(true);
  expect(sharesFiles("image/jpeg")).toBe(false);
  phone(true, () => {
    throw new TypeError("No.");
  });
  expect(sharesFiles("image/jpeg")).toBe(false);
  // A Mac has one too, but there a download is what's expected.
  phone(false, () => true);
  expect(sharesFiles("image/jpeg")).toBe(false);
});

it("gets a file once, and again when that didn't work", async () => {
  await Promise.all([fetchFile("/a", "a.jpg"), fetchFile("/a", "a.jpg")]);
  expect((await fetchFile("/a", "a.jpg")).name).toBe("a.jpg");
  expect(answers).toHaveBeenCalledTimes(1);
  answers.mockResolvedValueOnce(new Response("", { status: 500 }));
  await expect(fetchFile("/b", "b.jpg")).rejects.toThrow("Couldn't get");
  expect((await fetchFile("/b", "b.jpg")).name).toBe("b.jpg");
});

it("asks for another tap when the file took too long, and says nothing when it's closed", async () => {
  phone(true, () => true);
  const share = vi.mocked(navigator.share);
  expect(await shareFile("/c", "c.pdf")).toBe("done");
  expect(share.mock.calls[0]![0]!.files![0]!.name).toBe("c.pdf");
  share.mockRejectedValueOnce(new DOMException("", "NotAllowedError"));
  expect(await shareFile("/c", "c.pdf")).toBe("again");
  share.mockRejectedValueOnce(new DOMException("", "AbortError"));
  expect(await shareFile("/c", "c.pdf")).toBe("done");
  share.mockRejectedValueOnce(new DOMException("", "DataError"));
  await expect(shareFile("/c", "c.pdf")).rejects.toThrow();
});
