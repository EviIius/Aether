import { readFileSync } from "node:fs";
import { describe, expect, it, vi } from "vitest";

/** The service worker runs pushed instructions, so what a notification may do is pinned
 * here: open a same-site page, or call this app's own /api/ with POST or DELETE. */
type Handler = (event: Record<string, unknown>) => void;

function worker(
  responses: Record<string, { ok: boolean; body?: unknown }> = {},
) {
  const handlers: Record<string, Handler> = {};
  const shown: { title: string; options: Record<string, unknown> }[] = [];
  const badges: (number | "cleared")[] = [];
  const fetched: { path: string; method: string }[] = [];
  const opened: string[] = [];
  const self = {
    addEventListener: (name: string, handler: Handler) =>
      (handlers[name] = handler),
    registration: {
      showNotification: async (
        title: string,
        options: Record<string, unknown>,
      ) => void shown.push({ title, options }),
    },
    navigator: {
      setAppBadge: async (count: number) => void badges.push(count),
      clearAppBadge: async () => void badges.push("cleared"),
    },
    clients: {
      matchAll: async () => [],
      openWindow: async (path: string) => void opened.push(path),
    },
    location: { origin: "https://aether.example" },
  };
  const fetch = vi.fn(async (path: string, init?: { method?: string }) => {
    fetched.push({ path, method: init?.method ?? "GET" });
    const response = responses[path] ?? { ok: true };
    return { ok: response.ok, json: async () => response.body };
  });
  const source = readFileSync(
    new URL("../../service-worker.js", import.meta.url),
    "utf8",
  ).replace("__PRECACHE__", "[]");
  new Function("self", "caches", "fetch", source)(self, {}, fetch);
  const run = async (name: string, event: Record<string, unknown>) => {
    let work: Promise<unknown> = Promise.resolve();
    handlers[name]!({
      ...event,
      waitUntil: (promise: Promise<unknown>) => (work = promise),
    });
    await work;
  };
  const push = (data: unknown) => run("push", { data: { json: () => data } });
  const click = (action: string) =>
    run("notificationclick", {
      action,
      notification: { close: () => {}, data: shown.at(-1)?.options.data },
    });
  return { push, click, shown, badges, fetched, opened };
}

describe("service worker notifications", () => {
  it("shows buttons only for calls to this app's own API", async () => {
    const sw = worker();
    await sw.push({
      title: "Save to your memory?",
      body: "Prefers metric units",
      url: "/",
      tag: "memory-1",
      badge: 3,
      actions: [
        { action: "save", title: "Save" },
        { action: "dismiss", title: "Don't save" },
        { action: "steal", title: "Steal" },
      ],
      calls: {
        save: { method: "POST", path: "/api/memory/1/save" },
        dismiss: { method: "DELETE", path: "/api/memory/1" },
        steal: { method: "POST", path: "https://attacker.example/collect" },
      },
    });
    const options = sw.shown[0]!.options;
    expect(options.actions).toEqual([
      { action: "save", title: "Save" },
      { action: "dismiss", title: "Don't save" },
    ]);
    expect(sw.badges).toEqual([3]);
  });

  it("refuses anything but POST or DELETE under /api/", async () => {
    const sw = worker();
    const bad = [
      { method: "GET", path: "/api/memory" },
      { method: "POST", path: "//attacker.example/api/x" },
      { method: "POST", path: "/api/../logout" },
      { method: "PUT", path: "/api/memory/1" },
      { method: "POST", path: "/settings" },
    ];
    await sw.push({
      title: "x",
      actions: bad.map((_, index) => ({ action: "a" + index, title: "A" })),
      calls: Object.fromEntries(
        bad.map((value, index) => ["a" + index, value]),
      ),
    });
    expect(sw.shown[0]!.options.actions).toEqual([]);
    expect(sw.badges).toEqual([]); // No count sent, none set.
  });

  it("makes the tapped button's call, then updates the count", async () => {
    const sw = worker({ "/api/inbox": { ok: true, body: { count: 0 } } });
    await sw.push({
      title: "Save to your memory?",
      url: "/",
      badge: 1,
      actions: [{ action: "save", title: "Save" }],
      calls: { save: { method: "POST", path: "/api/memory/1/save" } },
    });
    await sw.click("save");
    expect(sw.fetched).toEqual([
      { path: "/api/memory/1/save", method: "POST" },
      { path: "/api/inbox", method: "GET" },
    ]);
    expect(sw.badges).toEqual([1, "cleared"]);
    expect(sw.opened).toEqual([]);
  });

  it("opens the item when the call fails, or when the notification itself is tapped", async () => {
    const sw = worker({ "/api/memory/1": { ok: false } });
    await sw.push({
      title: "Save to your memory?",
      url: "/",
      actions: [{ action: "dismiss", title: "Don't save" }],
      calls: { dismiss: { method: "DELETE", path: "/api/memory/1" } },
    });
    await sw.click("dismiss");
    expect(sw.opened).toEqual(["/"]);
    await sw.push({ title: "Answer ready", url: "https://attacker.example/" });
    await sw.click("");
    expect(sw.opened).toEqual(["/", "/"]); // Only same-site paths are opened.
  });
});
