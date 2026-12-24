import { afterEach, expect, test, vi } from "vitest";
import { Clip } from "./clip";

const piece = (value: number) => new Int16Array(320).fill(value);

/** A Mac that says how many bytes came to which address. */
function mac(answers: Partial<Record<"part" | "rest", number>> = {}) {
  const got: [string, number][] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (path: string, { body }: { body: ArrayBuffer }) => {
      const url = new URL(path, "https://mini.example");
      const part = url.pathname !== "/api/speech/hear";
      const rest = url.searchParams.has("clip");
      const kind = part ? "part" : rest ? "rest" : "whole";
      got.push([
        `${kind} ${url.searchParams.get("start") ?? "-"}`,
        body.byteLength,
      ]);
      const status = part
        ? (answers.part ?? 204)
        : rest
          ? (answers.rest ?? 200)
          : 200;
      return new Response(
        status === 204
          ? null
          : JSON.stringify(
              status === 200
                ? { text: " Hello. " }
                : { error: { code: "speech_parts", message: "" } },
            ),
        { status },
      );
    }),
  );
  return got;
}
const says = (clip: Clip, pieces: number) => {
  for (let n = 0; n < pieces; n++) clip.add(piece(n));
};
afterEach(() => vi.unstubAllGlobals());

test("only the last bit is left when he stops", async () => {
  const got = mac();
  const clip = new Clip(Array(20).fill(piece(1)), true);
  says(clip, 40); // 1.2 seconds with what was before them.
  expect(got).toEqual([
    ["part 0", 25 * 640],
    ["part 16000", 25 * 640],
  ]);
  expect(await clip.words("c1")).toBe("Hello.");
  expect(got.at(-1)).toEqual(["rest 32000", 10 * 640]);
  // He goes on: what was looked at is sent as a part as well, once.
  says(clip, 15);
  expect(got.at(-1)).toEqual(["part 32000", 25 * 640]);
  await clip.words();
  expect(got.at(-1)).toEqual(["rest 48000", 0]);
});

test("a short word goes as a whole, and so does all of it when a part got lost", async () => {
  const got = mac({ rest: 409 });
  const clip = new Clip([], true);
  says(clip, 10);
  await clip.words();
  expect(got).toEqual([["whole -", 10 * 640]]);
  says(clip, 20);
  await clip.words();
  expect(got.slice(1)).toEqual([
    ["part 0", 25 * 640],
    ["rest 16000", 5 * 640],
    ["whole -", 30 * 640],
  ]);
});

test("a Mac that takes no parts gets it all at the end", async () => {
  const got = mac({ part: 404 });
  const clip = new Clip([], true);
  says(clip, 25);
  await Promise.resolve();
  await new Promise((resolve) => setTimeout(resolve));
  says(clip, 30);
  await clip.words();
  expect(got).toEqual([
    ["part 0", 25 * 640],
    ["whole -", 55 * 640],
  ]);
  const plain = new Clip([], false);
  says(plain, 60);
  expect(got).toHaveLength(2);
  expect(plain.all()).toHaveLength(60 * 320);
});
