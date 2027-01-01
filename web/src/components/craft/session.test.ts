import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";
import type { CraftApp } from "@/lib/craft";
import type { Said } from "./link";
import { freeName, Session, type Around } from "./session";

/** An editor as frame.js lets it speak, and the Mac it's on. */
const word: CraftApp = {
  id: "wordcraft",
  name: "WordCraft",
  version: "1",
  opens: [".docx"],
  page: "/craft/wordcraft/1/",
  hosted: true,
  ask: "engine.execute",
  itself: true,
  dark: "",
  settings: { config: "calm" },
  large: [{ path: "a.wasm", address: "/craft/a", bytes: 3, packed: true }],
  fonts: [],
  fonts_as: "",
  slot: null,
};
const bytes = (text: string) => new TextEncoder().encode(text).buffer;
const text = (data: ArrayBuffer) => new TextDecoder().decode(data);

class Mac {
  file = "first";
  version = 1;
  lost: string[] = [];
  down = false;
  sent: string[] = [];
  kept: { ref: string; name: string; text: string }[] = [];

  fetch = async (url: string, init?: RequestInit) => {
    const at = new URL(url, "http://mac.example");
    const json = (body: unknown, status = 200) =>
      new Response(JSON.stringify(body), { status });
    if (this.down) throw new TypeError("Failed to fetch");
    if (at.pathname === "/craft/a") return new Response(new Uint8Array(3));
    if (at.pathname === "/api/files/content")
      return new Response(this.file, {
        headers: { ETag: `"${this.version}"` },
      });
    if (at.pathname === "/api/files/info")
      return json({ version: String(this.version) });
    if (at.pathname === "/api/craft/trial") return json({ lost: this.lost });
    if (at.pathname === "/api/docs") return json(this.kept);
    if (at.pathname === "/api/docs/upload") {
      const file = (init!.body as FormData).get("file") as File;
      const ref = `doc:${this.kept.length + 2}`;
      this.kept.push({ ref, name: file.name, text: await file.text() });
      return json({ ref, name: file.name });
    }
    if (at.pathname === "/api/craft/file") {
      if (at.searchParams.get("version") !== String(this.version))
        return json({ error: { code: "file_changed", message: "No." } }, 409);
      this.file = text(init!.body as ArrayBuffer);
      this.sent.push(at.searchParams.get("first")!);
      return json({ version: String(++this.version) });
    }
    return json({}, 404);
  };
}

type Told = { kind: string; id: number; name: string; bytes: ArrayBuffer };
class Editor {
  told: (Told & Record<string, unknown>)[] = [];
  name = "";
  text = "";
  silent = false;
  content = {
    postMessage: (said: Told & Record<string, unknown>) => {
      this.told.push(said);
      queueMicrotask(() => this.hear(said));
    },
  };
  frame = { contentWindow: this.content } as unknown as HTMLIFrameElement;

  say(said: Said, from: { source?: unknown; origin?: string } = {}) {
    const event = Object.assign(new Event("message"), {
      data: { craft: "wordcraft", ...said },
      source: this.content,
      origin: "null",
      ...from,
    });
    window.dispatchEvent(event);
  }
  type(more: string) {
    this.text += more;
    this.say({ kind: "dirty", dirty: true });
  }
  save(more: Partial<Said & { kind: "save" }> = {}) {
    this.say({
      ...{ kind: "save", name: this.name, as: false, copy: false },
      bytes: bytes(this.text),
      ...more,
    });
    this.say({ kind: "dirty", dirty: false });
  }
  private hear(said: Told & Record<string, unknown>) {
    if (said.kind === "start") this.say({ kind: "ready", version: "1" });
    if (said.kind === "open") {
      this.name = said.name;
      this.text = text(said.bytes);
    }
    if (said.kind !== "ask" || this.silent) return;
    const { command } = said.params as { command: string };
    this.say({ kind: "answer", id: said.id, result: null });
    if (command === "file.save") this.save();
  }
}

let mac: Mac, editor: Editor, session: Session, around: Around;
const file = { ref: "doc:1", name: "Plan.docx" };
const now = () => session.now.getState();
const wait = (time: number) => vi.advanceTimersByTimeAsync(time);

beforeEach(() => {
  vi.useFakeTimers();
  mac = new Mac();
  editor = new Editor();
  vi.stubGlobal("window", new EventTarget());
  vi.stubGlobal("location", { origin: "http://mac.example" });
  vi.stubGlobal("fetch", mac.fetch);
  around = {
    dark: () => true,
    mine: vi.fn(async () => true),
    again: vi.fn(),
    handed: vi.fn(),
    link: vi.fn(),
    fonts: async () => [],
  };
});
afterEach(() => {
  session.close();
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

async function open(app = word, ref = file.ref) {
  session = new Session(() => editor.frame, app, { ...file, ref }, around);
  void session.start();
  editor.say({ kind: "hello" });
  await wait(1_000);
}

describe("a file in a full editor", () => {
  test("is opened with what the editor needs, and looks as Aether does", async () => {
    await open();
    expect(now().stage).toBe("open");
    const [start, opened] = editor.told;
    expect(start).toMatchObject({ dark: true, kept: { config: "calm" } });
    expect(Object.keys(start.files as object)).toEqual(["a.wasm"]);
    expect([opened.name, editor.text]).toEqual(["Plan.docx", "first"]);
    // It was saved once, to see what it leaves out. Nothing was kept of that.
    expect([mac.file, mac.sent]).toEqual(["first", []]);
  });

  test("saves itself as he types, and keeps what it was the first time", async () => {
    await open();
    editor.type(", then more");
    expect(now().saving).toBe("changed");
    await wait(3_000);
    expect([now().saving, mac.file]).toEqual(["saved", "first, then more"]);
    editor.type(", and more");
    await wait(3_000);
    expect(mac.sent).toEqual(["true", "false"]);
  });

  test("has the last words in it when it's closed", async () => {
    await open();
    editor.type("!");
    const finished = session.finish();
    await wait(100);
    expect([await finished, mac.file]).toEqual([true, "first!"]);
  });

  test("goes into a copy when something in it can't be kept", async () => {
    mac.lost = ["1 chart"];
    await open();
    expect(now()).toMatchObject({ lost: ["1 chart"], copy: "wanted" });
    editor.type("!");
    await wait(3_000);
    expect(mac.file).toBe("first");
    expect(mac.kept).toEqual([
      { ref: "doc:2", name: "Plan (WordCraft).docx", text: "first!" },
    ]);
    expect(now()).toMatchObject({ copy: "made", file: { ref: "doc:2" } });
  });

  test("is changed itself if he says so", async () => {
    mac.lost = ["1 chart"];
    await open();
    session.over();
    editor.type("!");
    await wait(3_000);
    expect([mac.file, mac.kept]).toEqual(["first!", []]);
  });

  test("of a chat is changed there, where its original stays anyway", async () => {
    mac.lost = ["1 chart"];
    await open(word, "attachment:1");
    expect(now()).toMatchObject({ lost: ["1 chart"], copy: "" });
  });

  test("is tried again until the Mac is there", async () => {
    await open();
    mac.down = true;
    editor.type("!");
    await wait(3_000);
    expect(now().saving).toBe("failed");
    mac.down = false;
    await wait(5_500);
    expect([now().saving, mac.file]).toEqual(["saved", "first!"]);
  });

  test("that was changed elsewhere is his to decide about", async () => {
    await open();
    mac.version = 7;
    mac.file = "another";
    editor.type("!");
    await wait(3_000);
    expect(around.mine).toHaveBeenCalledOnce();
    // What was there is kept under Earlier versions.
    expect([mac.file, mac.sent]).toEqual(["first!", ["true"]]);
    vi.mocked(around.mine).mockResolvedValue(false);
    mac.version = 9;
    editor.type("?");
    await wait(3_000);
    expect([around.again, mac.file]).toEqual([expect.anything(), "first!"]);
    expect(around.again).toHaveBeenCalledOnce();
  });

  test("that it can't open says so", async () => {
    session = new Session(() => editor.frame, word, file, around);
    void session.start();
    editor.say({ kind: "hello" });
    await wait(10);
    editor.say({ kind: "failed", error: "It isn't a document." });
    await wait(1_000);
    expect(now()).toMatchObject({
      stage: "failed",
      problem: "It isn't a document.",
    });
  });
});

describe("what an editor makes besides", () => {
  test("a copy is handed on, and the file stays what it is", async () => {
    await open();
    editor.save({ name: "Plan.pdf", copy: true });
    await wait(10);
    expect(around.handed).toHaveBeenCalledWith("Plan.pdf", expect.anything());
    expect(mac.file).toBe("first");
  });

  test("saved as another file, that's the one he goes on with", async () => {
    mac.kept = [{ ref: "doc:1", name: "Plan.docx", text: "" }];
    await open();
    editor.save({ as: true });
    await wait(10);
    expect(now().file).toEqual({ ref: "doc:3", name: "Plan 2.docx" });
    expect(mac.file).toBe("first");
  });

  test("a name that's taken is counted on", () => {
    expect(freeName("Plan.docx", [])).toBe("Plan.docx");
    expect(freeName("Plan.docx", ["plan.docx", "Plan 2.docx"])).toBe(
      "Plan 3.docx",
    );
    expect(freeName("Plan", ["Plan"])).toBe("Plan 2");
  });
});

test("nobody else is listened to", async () => {
  await open();
  const other = { source: {}, origin: "null" };
  editor.say({ kind: "link", url: "https://larch.example" }, other);
  editor.say(
    { kind: "link", url: "https://larch.example" },
    { origin: "https://larch.example" },
  );
  expect(around.link).not.toHaveBeenCalled();
  editor.say({ kind: "link", url: "https://larch.example" });
  expect(around.link).toHaveBeenCalledOnce();
});
