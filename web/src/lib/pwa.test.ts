import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { useRuns } from "@/stores/runs";
import { drafts, keepDrafts } from "./composer-drafts";
import { markUnfinished, nothingToLose } from "./pwa";

/* When a page may load itself again for a new version. */
let open: string | null = null;
let guards: ((event: Event) => void)[] = [];
beforeEach(() => {
  open = null;
  guards = [];
  drafts.clear();
  useRuns.setState({ runs: {} });
  vi.stubGlobal("document", { querySelector: () => open });
  vi.stubGlobal("window", {
    dispatchEvent: (event: Event) => {
      guards.forEach((guard) => guard(event));
      return !event.defaultPrevented;
    },
  });
});
afterEach(() => vi.unstubAllGlobals());

it("loses nothing on a page where nothing is going on", () => {
  drafts.set("new", "  \n");
  expect(nothingToLose()).toBe(true);
});

it("waits for unsent words, open sheets, files and running answers", () => {
  drafts.set("chat", "Half a thought");
  expect(nothingToLose()).toBe(false);
  drafts.clear();
  open = "sheet";
  expect(nothingToLose()).toBe(false);
  open = null;
  markUnfinished("files", true);
  expect(nothingToLose()).toBe(false);
  markUnfinished("files", false);
  const run = { chatId: "chat", message: {} as never, steps: [] };
  useRuns.getState().put("one", { ...run, stage: "generating" });
  expect(nothingToLose()).toBe(false);
  useRuns.getState().patch("one", { stage: "done" });
  expect(nothingToLose()).toBe(true);
});

it("asks what would ask before the page closes", () => {
  guards.push((event) => event.preventDefault());
  expect(nothingToLose()).toBe(false);
});

it("keeps unsent words for the page that comes after", async () => {
  const store = new Map<string, string>();
  vi.stubGlobal("sessionStorage", {
    getItem: (key: string) => store.get(key) ?? null,
    setItem: (key: string, value: string) => store.set(key, value),
    removeItem: (key: string) => store.delete(key),
  });
  drafts.set("chat", "Half a thought");
  drafts.set("new", " ");
  keepDrafts();
  vi.resetModules();
  const next = await import("./composer-drafts");
  expect([...next.drafts]).toEqual([["chat", "Half a thought"]]);
  expect(store.size).toBe(0);
});
