import { createStore } from "zustand/vanilla";
import { ApiError } from "@/lib/api";
import { craftFiles, type CraftApp, type CraftFont } from "@/lib/craft";
import { docs, files } from "@/lib/files";
import { absent, base64, fontNamed, namesIn, type Absent } from "./fonts";
import { Link, type Said } from "./link";
import { partsOf } from "./parts";
import { keepSetting, settingsOf } from "./settings";

export type File = { ref: string; name: string };
/** How it is with a file in an editor. */
export type Now = {
  /** The editor is fetched, it starts, the file is in it; or that didn't work. */
  stage: "getting" | "starting" | "open" | "failed";
  /** How much of it is here, from 0 to 1. */
  share: number;
  /** Where what's changed goes: the file that was opened, or a copy of it. */
  file: File;
  saving: "" | "changed" | "saving" | "saved" | "failed";
  /** What of the file the editor can't keep. */
  lost: string[];
  /** So what's changed goes into a copy, which there is once something is. */
  copy: "" | "wanted" | "made";
  problem?: string;
  /** The font where he is in it, and those the file names that aren't to be had. */
  font?: string;
  absent: Absent[];
};

export const atFirst = (file: File): Now => ({
  stage: "getting",
  share: 0,
  file,
  saving: "",
  lost: [],
  copy: "",
  absent: [],
});

/** What only the window around it can do. */
export type Around = {
  dark: () => boolean;
  /** The file was changed by somebody else meanwhile: whether what's here is to stay. */
  mine: () => Promise<boolean>;
  /** And if it isn't: it's opened again. */
  again: () => void;
  /** A copy or an export, under a name of its own. */
  handed: (name: string, bytes: ArrayBuffer) => void;
  link: (url: string) => void;
  /** The fonts on the Mac. */
  fonts: () => Promise<CraftFont[]>;
};

const pause = (time: number) =>
  new Promise<void>((done) => setTimeout(done, time));
/** So long it takes to start, at the most, and to hand over a file. */
const SLOW = 90_000;
const HANDS = 20_000;
/** What he does is put away so often; less often when the file is a large one. */
const SOON = 2_500;
const AGAIN = 5_000;
const CALM = 350;
const SHORT = 2_500;

const beside = (name: string, app: string) =>
  name.replace(/(\.\w+)?$/, (end) => ` (${app})${end}`);
/** "Plan.docx", or "Plan 2.docx" where there's one already. */
export function freeName(name: string, taken: string[]) {
  const there = new Set(taken.map((one) => one.toLowerCase()));
  for (let n = 1; ; n++) {
    const next =
      n < 2 ? name : name.replace(/(\.\w+)?$/, (end) => ` ${n}${end}`);
    if (!there.has(next.toLowerCase())) return next;
  }
}
/** Puts something an editor made into Files. */
export async function keepInFiles(name: string, bytes: ArrayBuffer) {
  const taken = (await docs.list()).map((doc) => doc.name);
  return docs.upload(new File([bytes], freeName(name, taken)));
}

/** A file in a full editor, from opening it to closing it. */
export class Session {
  readonly now;
  /** What the editor calls the file, whatever it's saved as. */
  private called: string;
  private link: Link;
  private version = "";
  private dirty = false;
  private trying = false;
  private stored = false;
  private closed = false;
  private took = 0;
  private late?: ReturnType<typeof setTimeout>;
  private calm?: ReturnType<typeof setTimeout>;
  /** The names of the fonts it has been given from the Mac. */
  private given = new Set<string>();
  /** One save after the other. */
  private line: Promise<unknown> = Promise.resolve();
  /** What couldn't be saved yet. */
  private left?: ArrayBuffer;
  private heard = new Map<string, () => void>();
  private first = new Map<string, Promise<void>>();

  constructor(
    frame: () => HTMLIFrameElement | null,
    private app: CraftApp,
    file: File,
    private around: Around,
  ) {
    this.called = file.name;
    this.now = createStore<Now>(() => atFirst(file));
    for (const kind of ["hello", "ready"])
      this.first.set(
        kind,
        new Promise((done) => this.heard.set(kind, () => done())),
      );
    this.link = new Link(frame, app.id, (said) => void this.hear(said));
  }

  private set(now: Partial<Now>) {
    if (!this.closed) this.now.setState(now);
  }

  async start() {
    const { file } = this.now.getState();
    try {
      const [{ bytes, version }, parts] = await Promise.all([
        craftFiles.read(file.ref),
        partsOf(this.app, (share) => this.set({ share })),
        this.first.get("hello"),
      ]);
      if (this.closed) return;
      this.version = version;
      this.set({ stage: "starting" });
      const { fonts, slot } = this.app;
      const letters = fonts.map(({ path }) => ({
        name: path,
        bytes: parts[path].bytes,
      }));
      for (const { name } of letters) delete parts[name];
      const own = slot &&
        letters[0] && {
          starts: slot.starts,
          size: slot.bytes,
          bytes: letters[0].bytes,
        };
      this.link.tell(
        "start",
        {
          files: parts,
          kept: { ...this.app.settings, ...settingsOf(this.app.id) },
          dark: this.around.dark(),
          ...(own && { own }),
        },
        Object.values(parts).map((part) => part.bytes),
      );
      const late = pause(SLOW).then(() => {
        throw new Error(`${this.app.name} didn't start.`);
      });
      late.catch(() => {});
      await Promise.race([this.first.get("ready"), late]);
      if (this.closed) return;
      this.shade(this.around.dark());
      if (!own) await this.dress(letters);
      this.link.tell("open", { name: file.name, bytes }, [bytes]);
      await pause(350); // It's drawn by then, or says itself that it's at it.
      if (this.now.getState().stage === "failed") return;
      this.set({ stage: "open" });
      if (this.app.itself) await this.trial();
      void this.lacks().catch(() => {});
    } catch (problem) {
      this.failed(problem instanceof Error ? problem.message : "");
    }
  }

  /** Gives it the twins of Office's fonts, and those of the Mac's that the file is set in, before
   * there's a file in it. */
  private async dress(twins: { name: string; bytes: ArrayBuffer }[]) {
    await Promise.all(twins.map(({ name, bytes }) => this.take(name, bytes)));
    if (!this.letters) return;
    const named = craftFiles.asked(this.now.getState().file.ref);
    const mac = named.then(async (names) => {
      const fonts = names.length ? await this.around.fonts() : [];
      const found = names.flatMap((name) => fontNamed(name, fonts) ?? []);
      await Promise.all(found.map((font) => this.give(font)));
    });
    // It opens without them rather than late, and has them a moment after.
    await Promise.race([mac.catch(() => {}), pause(SHORT)]);
  }

  private async take(name: string, bytes: ArrayBuffer) {
    if (this.app.fonts_as === "files")
      return this.link.tell("open", { name, bytes }, [bytes]);
    const params = { data: await base64(bytes) };
    await this.command("font.add", params).catch(() => {});
  }

  /** Whether it can be told a font, and asked for the ones of a file. */
  get letters() {
    return this.app.fonts_as === "files" || this.app.fonts_as === "add";
  }

  /** A font of the Mac's, with its bold and italic. */
  private async give(font: CraftFont) {
    if (this.given.has(font.name)) return;
    this.given.add(font.name);
    await Promise.all(
      font.files.map(async ({ id }) =>
        this.take(`${id}.ttf`, await craftFiles.font(id)),
      ),
    );
  }

  /** Which fonts of the file aren't to be had: WordCraft says so, and what stands in for them. */
  private async lacks() {
    if (!this.letters) return;
    void this.look();
    if (this.app.fonts_as !== "files") return;
    const names = namesIn(await this.command("font.missing"));
    const fonts = names.length ? await this.around.fonts() : [];
    this.set({ absent: absent(names, fonts) });
  }

  /** Which font there is where he is. */
  private async look() {
    const now = await this.command("format.state").catch(() => undefined);
    const { font } = (now ?? {}) as { font?: unknown };
    this.set({ font: typeof font === "string" ? font : undefined });
  }

  /** What's chosen gets this font, or what he types next. */
  async write(name: string, fonts: CraftFont[]) {
    const found = fontNamed(name, fonts);
    if (found) await this.give(found).catch(() => {});
    const key = this.app.fonts_as === "files" ? "name" : "family";
    await this.command("format.font", { [key]: name });
    await this.look();
  }

  private failed(problem: string) {
    this.set({ stage: "failed", problem });
  }

  /** It saves the file once as it is, to see what it leaves out. */
  private async trial() {
    this.trying = true;
    // Until the file is in it, it has an empty one.
    for (let times = 0; times < 20 && this.trying && !this.closed; times++) {
      await this.command("file.save").catch(() => {});
      if (this.trying) await pause(300);
    }
    this.trying = false;
  }

  private command(command: string, params: object = {}) {
    return this.link.ask(this.app.ask, { command, params });
  }

  private async hear(said: Said) {
    if (this.closed) return;
    this.heard.get(said.kind)?.();
    switch (said.kind) {
      case "dirty":
        this.dirty = said.dirty;
        if (!said.dirty) return;
        this.set({ saving: "changed" });
        return this.soon();
      case "save":
        return this.saved(said);
      case "failed":
        if (this.now.getState().stage !== "open") this.failed(said.error);
        return;
      case "kept":
        return keepSetting(this.app.id, said.key, said.value);
      case "link":
        return this.around.link(said.url);
      case "touched":
        if (!this.letters || this.now.getState().stage !== "open") return;
        clearTimeout(this.calm);
        this.calm = setTimeout(() => void this.look(), CALM);
    }
  }

  private async saved(said: Said & { kind: "save" }) {
    const { name, bytes, id } = said;
    const own = name === this.called && !said.copy && !said.as;
    if (this.trying) {
      if (!own) return;
      this.trying = false;
      const { file } = this.now.getState();
      const { lost } = await craftFiles
        .trial(file.ref, this.version, bytes)
        .catch(() => ({ lost: [] as string[] }));
      // One of his own files stays as it is. Of others there's the original anyway.
      const copy = lost.length && file.ref.startsWith("doc:") ? "wanted" : "";
      return this.set({ lost, copy });
    }
    if (said.as) {
      // From now on it's the other file that's open in there.
      this.called = name;
      this.line = this.line.then(() => this.make(name, bytes));
    } else if (own) this.line = this.line.then(() => this.store(bytes));
    else return this.around.handed(name, bytes);
    await this.line;
    if (id !== undefined) this.link.tell("saved", { id });
    this.heard.get("stored")?.();
  }

  /** What's changed goes into a file of its own. */
  private async make(name: string, bytes: ArrayBuffer) {
    try {
      const made = await keepInFiles(name, bytes);
      this.version = (await files.info(made.ref)).version;
      this.stored = true;
      this.left = undefined;
      const file = { ref: made.ref, name: made.name };
      this.set({ file, saving: "saved", copy: "made" });
    } catch (problem) {
      this.unsaved(bytes, problem);
    }
  }

  private async store(bytes: ArrayBuffer) {
    const began = performance.now();
    this.set({ saving: "saving" });
    const { file, copy } = this.now.getState();
    if (copy === "wanted")
      return this.make(beside(file.name, this.app.name), bytes);
    try {
      const { ref } = file;
      const saved = await craftFiles.save(
        ref,
        this.version,
        bytes,
        !this.stored,
      );
      this.version = saved.version;
      this.stored = true;
      this.left = undefined;
      this.took = performance.now() - began;
      this.set({ saving: this.dirty ? "changed" : "saved" });
    } catch (problem) {
      if (!(problem instanceof ApiError) || problem.code !== "file_changed")
        return this.unsaved(bytes, problem);
      if (!(await this.around.mine())) return this.around.again();
      this.version = (await files.info(file.ref)).version;
      this.stored = false; // The other one is kept under Earlier versions.
      await this.store(bytes);
    }
  }

  /** It's tried again until it's there. */
  private unsaved(bytes: ArrayBuffer, problem: unknown) {
    this.left = bytes;
    const why = problem instanceof ApiError ? problem.message : undefined;
    this.set({ saving: "failed", problem: why });
    setTimeout(() => {
      if (this.closed || this.left !== bytes) return;
      this.line = this.line.then(async () => {
        if (this.left === bytes) await this.store(bytes);
      });
    }, AGAIN);
  }

  private soon() {
    if (!this.app.itself) return;
    this.late ??= setTimeout(
      () => {
        this.late = undefined;
        if (this.dirty) void this.save().catch(() => {});
      },
      Math.max(SOON, this.took * 12),
    );
  }

  /** Has the editor hand over the file as it is now. Whether it's there by then. */
  async save(): Promise<boolean> {
    const there = new Promise<boolean>((done) =>
      this.heard.set("stored", () => done(true)),
    );
    if (this.app.ask) await this.command("file.save");
    else void this.press(there);
    const handed = await Promise.race([there, pause(HANDS).then(() => false)]);
    this.heard.delete("stored");
    return handed && this.now.getState().saving !== "failed";
  }

  /** One that can't be asked is saved with its keys. It may ask how (a picture's quality), and
   * what it suggests is fine. */
  private async press(there: Promise<unknown>) {
    let done = false;
    void there.then(() => (done = true));
    this.link.tell("press", { key: "s", code: "KeyS", command: true });
    for (let times = 0; times < 2; times++) {
      await pause(900);
      if (done || this.closed) return;
      this.link.tell("press", { key: "Enter", code: "Enter" });
    }
  }

  /** All that was done is in the file by then, or this says it isn't. */
  async finish(): Promise<boolean> {
    clearTimeout(this.late);
    this.late = undefined;
    await this.line;
    if (this.left) await this.store(this.left);
    if (!this.dirty) return !this.left;
    return this.save().catch(() => false);
  }

  /** His files may lose what the editor can't keep: it was asked. */
  over() {
    this.set({ copy: "" });
  }

  paint(dark: boolean) {
    this.link.tell("paint", { dark });
    if (this.now.getState().stage === "open") this.shade(dark);
  }

  /** One that doesn't go by the page it's in is told. */
  private shade(dark: boolean) {
    if (this.app.dark)
      void this.command(this.app.dark, { on: dark }).catch(() => {});
  }

  close() {
    this.closed = true;
    clearTimeout(this.late);
    clearTimeout(this.calm);
    this.link.close();
  }
}
