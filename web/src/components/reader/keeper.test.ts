import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { Keeper, type Keeping } from "./keeper";

beforeEach(() => void vi.useFakeTimers());
afterEach(() => void vi.useRealTimers());

function kept(save: (last: boolean) => Promise<boolean> = async () => true) {
  const states: Keeping[] = [];
  const saves = vi.fn(save);
  const keeper = new Keeper(saves, (state) => states.push(state));
  return { keeper, saves, states, now: () => states.at(-1) };
}
const after = (time: number) => vi.advanceTimersByTimeAsync(time);
const slow = (time: number) => () =>
  new Promise<boolean>((done) => setTimeout(() => done(true), time));

describe("a file that saves itself", () => {
  it("waits for a pause, and not longer than eight seconds", async () => {
    const { keeper, saves, now } = kept();
    keeper.touch();
    await after(1000);
    keeper.touch();
    await after(1000);
    expect(saves).not.toHaveBeenCalled();
    expect(now()).toBe("saving");
    await after(300);
    expect(saves).toHaveBeenCalledTimes(1);
    expect(now()).toBe("saved");
    // Somebody who doesn't stop typing.
    for (let n = 0; n < 17; n++) {
      keeper.touch();
      await after(500);
    }
    expect(saves).toHaveBeenCalledTimes(2);
  });

  it("saves one after the other, and again what's typed meanwhile", async () => {
    let running = 0;
    const { keeper, saves, now } = kept(async () => {
      expect(++running).toBe(1);
      await slow(700)();
      running--;
      return true;
    });
    keeper.touch();
    await after(1300);
    keeper.touch();
    const flushed = Promise.all([keeper.flush(), keeper.flush(true)]);
    await after(1400);
    expect(await flushed).toEqual([true, true]);
    expect(saves).toHaveBeenCalledTimes(2);
    expect(now()).toBe("saved");
    // With nothing new there's nothing to do.
    expect(await keeper.flush(true)).toBe(true);
    expect(saves).toHaveBeenCalledTimes(2);
  });

  it("tries again, less and less often, until it's there", async () => {
    let works = false;
    const { keeper, saves, states, now } = kept(async () => {
      if (!works) throw new Error("No connection");
      return true;
    });
    keeper.touch();
    await after(1200);
    expect(now()).toBe("failed");
    await after(2500);
    expect(saves).toHaveBeenCalledTimes(2);
    await after(4900);
    expect(saves).toHaveBeenCalledTimes(2);
    // Typing goes on, and it goes on saying that it isn't saved.
    keeper.touch();
    expect(now()).toBe("failed");
    works = true;
    await after(1200);
    expect(now()).toBe("saved");
    expect(states.filter((one) => one === "saved")).toHaveLength(1);
    keeper.touch();
    expect(now()).toBe("saving");
  });

  it("gives a large file its time", async () => {
    const { keeper, saves } = kept(slow(3000));
    keeper.touch();
    await after(1200 + 3000);
    keeper.touch();
    await after(8000);
    expect(saves).toHaveBeenCalledTimes(1);
    await after(1100);
    expect(saves).toHaveBeenCalledTimes(2);
  });

  it("waits for what's half typed, but not when the file is left", async () => {
    const { keeper, saves, now } = kept(async (last) => last);
    keeper.touch();
    await after(20_000);
    expect(saves).toHaveBeenCalledTimes(1);
    expect(now()).toBe("saving");
    expect(await keeper.flush(true)).toBe(true);
    expect(saves).toHaveBeenLastCalledWith(true);
    expect(now()).toBe("saved");
  });

  it("forgets what's given up", async () => {
    const { keeper, saves } = kept();
    keeper.touch();
    keeper.forget();
    await after(10_000);
    expect(await keeper.flush()).toBe(true);
    expect(saves).not.toHaveBeenCalled();
  });
});
