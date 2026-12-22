import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { Autosaver, type SaveState } from "./autosave";

beforeEach(() => vi.useFakeTimers());
afterEach(() => vi.useRealTimers());

function setup(write: (value: number) => Promise<boolean>) {
  const states: SaveState[] = [];
  const saver = new Autosaver<number>(write, (state) => states.push(state));
  return { saver, states };
}

it("saves a tap at once and typing when it settles, newest value only", async () => {
  const write = vi.fn(async () => true);
  const { saver, states } = setup(write);
  saver.push(1);
  await vi.runAllTimersAsync();
  expect(write.mock.calls).toEqual([[1]]);
  saver.push(2, 900);
  saver.push(3, 900);
  await vi.advanceTimersByTimeAsync(899);
  expect(write).toHaveBeenCalledTimes(1);
  await vi.advanceTimersByTimeAsync(1);
  expect(write.mock.calls).toEqual([[1], [3]]);
  expect(states).toEqual([
    "saving",
    "saved",
    "waiting",
    "waiting",
    "saving",
    "saved",
  ]);
  expect(saver.pending).toBe(false);
});

it("never overlaps saves, and ends on the last change", async () => {
  let active = 0;
  const seen: number[] = [];
  const { saver } = setup(async (value) => {
    expect(++active).toBe(1);
    await new Promise((resolve) => setTimeout(resolve, 50));
    active--;
    seen.push(value);
    return true;
  });
  saver.push(1);
  await vi.advanceTimersByTimeAsync(10);
  saver.push(2);
  saver.push(3);
  await vi.runAllTimersAsync();
  expect(seen).toEqual([1, 3]);
});

it("waits for the field to lose focus when asked to, and says when a save failed", async () => {
  let ok = false;
  const write = vi.fn(async () => {
    if (!ok) throw new Error("offline");
    return true;
  });
  const { saver, states } = setup(write);
  saver.push(8, null);
  await vi.runAllTimersAsync();
  expect(write).not.toHaveBeenCalled();
  await saver.flush();
  expect(states.at(-1)).toBe("failed");
  ok = true;
  saver.push(8);
  await vi.runAllTimersAsync();
  expect(states.at(-1)).toBe("saved");
});

it("drops a value that stopped being valid before it was saved", async () => {
  const write = vi.fn(async () => true);
  const { saver } = setup(write);
  saver.push(5, 900);
  saver.drop();
  await vi.runAllTimersAsync();
  expect(write).not.toHaveBeenCalled();
});
