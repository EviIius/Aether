// What sits between a full editor and the page around it (SPEC §F28, server/app/craft/page.py).
//
// The editor runs in this page, and the browser gives the page no origin: nothing of Aether's can be
// reached from here. What the editor opens, what it saves and what it asks for go through this, as
// messages. The large files it needs to start come that way too, since a page without an origin
// keeps nothing for the next time.
(() => {
  const app = document.currentScript.dataset.app;
  const canvas = document.querySelector("canvas");
  const hosted = canvas.dataset.host === "page";
  const around = window.parent;
  const base = location.pathname.replace(/[^/]*$/, "");
  /** To the page around it, and only if that's Aether's: this one came from the same address. */
  const tell = (kind, said = {}, give = []) =>
    around.postMessage({ craft: app, kind, ...said }, location.origin, give);

  // What it's started with -----------------------------------------------------------------------

  const files = new Map();
  const kept = new Map();
  let begin;
  const started = new Promise((done) => (begin = done));
  const start = (told) => {
    for (const [path, file] of Object.entries(told.files ?? {}))
      files.set(path, file);
    for (const [key, value] of Object.entries(told.kept ?? {}))
      kept.set(key, String(value));
    dark = !!told.dark;
    own = told.own;
    begin();
  };

  // An editor looks as Aether does, which isn't always as the rest of the Mac does.
  let dark = false;
  const asked = new Set();
  const match = window.matchMedia.bind(window);
  window.matchMedia = (media) => {
    const [, wanted] = /prefers-color-scheme:\s*(dark|light)/.exec(media) ?? [];
    if (!wanted) return match(media);
    const list = Object.assign(new EventTarget(), { media, onchange: null });
    Object.defineProperty(list, "matches", {
      get: () => (wanted === "dark") === dark,
    });
    asked.add(list);
    return list;
  };
  const paint = (now) => {
    if (now === dark) return;
    dark = now;
    for (const list of asked) {
      const event = Object.assign(new Event("change"), {
        matches: list.matches,
        media: list.media,
      });
      list.dispatchEvent(event);
      list.onchange?.(event);
    }
  };

  const LARGE = /(?:^|\/)(?!.*worker)[^/]*(?:\.wasm|\.part-[a-z]+)$/;
  const plain = window.fetch.bind(window);
  window.fetch = async (what, how) => {
    const { pathname } = new URL(
      what instanceof Request ? what.url : what,
      location.href,
    );
    const path = pathname.startsWith(base)
      ? decodeURIComponent(pathname.slice(base.length))
      : "";
    if (!LARGE.test(path)) return plain(what, how);
    await started;
    const file = files.get(path);
    if (!file) return plain(what, how);
    files.delete(path); // It's asked for once, and is large.
    const body = new Blob([file.bytes]).stream();
    const type = path.endsWith(".wasm")
      ? "application/wasm"
      : "application/octet-stream";
    return new Response(
      file.packed ? body.pipeThrough(new DecompressionStream("gzip")) : body,
      { headers: { "Content-Type": type } },
    );
  };

  /** Puts a font in the place of the one an editor has in it (fonts.py). */
  const letters = (memory, { starts, size, bytes }) => {
    const all = new Uint8Array(memory.buffer);
    const first = Uint8Array.from(starts.match(/../g), (two) =>
      parseInt(two, 16),
    );
    // It's looked for by a letter that's rare among so many zeros.
    const rare = first.findIndex((byte) => byte > 0x40);
    for (
      let at = all.indexOf(first[rare]);
      at >= 0;
      at = all.indexOf(first[rare], at + 1)
    ) {
      const from = at - rare;
      if (from < 0 || !first.every((byte, n) => all[from + n] === byte))
        continue;
      all.fill(0, from, from + size);
      all.set(new Uint8Array(bytes), from);
      return;
    }
  };
  let own;
  const streaming = WebAssembly.instantiateStreaming;
  WebAssembly.instantiateStreaming = async (...told) => {
    const made = await streaming.apply(WebAssembly, told);
    const { memory } = made.instance.exports;
    if (own && memory && own.bytes.byteLength <= own.size) letters(memory, own);
    return made;
  };

  // What it remembers: its settings ----------------------------------------------------------------

  const shelf = (things, changed) => ({
    get length() {
      return things.size;
    },
    key: (at) => [...things.keys()][at] ?? null,
    getItem: (key) => things.get(String(key)) ?? null,
    setItem(key, value) {
      things.set(String(key), String(value));
      changed?.(String(key), String(value));
    },
    removeItem(key) {
      if (things.delete(String(key))) changed?.(String(key), null);
    },
    clear() {
      for (const key of [...things.keys()]) this.removeItem(key);
    },
  });
  const put = (name, value) =>
    Object.defineProperty(window, name, { configurable: true, value });
  put(
    "localStorage",
    shelf(kept, (key, value) => tell("kept", { key, value })),
  );
  put("sessionStorage", shelf(new Map()));

  // What it saves ----------------------------------------------------------------------------------

  // An editor that can't be given files by a page saves with a download. That's what this one
  // would be, too, for a copy or a picture of a page that an editor makes some other way.
  const blobs = new Map();
  const address = URL.createObjectURL.bind(URL);
  URL.createObjectURL = (thing) => {
    const url = address(thing);
    if (thing instanceof Blob) blobs.set(url, thing);
    return url;
  };
  const forget = URL.revokeObjectURL.bind(URL);
  URL.revokeObjectURL = (url) => {
    blobs.delete(url);
    forget(url);
  };
  const click = HTMLElement.prototype.click;
  HTMLAnchorElement.prototype.click = function () {
    const blob = this.download ? blobs.get(this.href) : undefined;
    if (!blob) return click.call(this);
    const { download: name } = this;
    void blob
      .arrayBuffer()
      .then((bytes) =>
        tell("save", { name, as: false, copy: hosted, bytes }, [bytes]),
      );
  };

  // A link in a document, or to its makers.
  window.open = (url) => {
    if (url) tell("link", { url: String(new URL(url, location.href)) });
    return null;
  };

  // The editor's own messages ------------------------------------------------------------------------

  const ready = (version = "") => {
    // It may hand over copies as what they are, and not as the document's own file.
    if (hosted) give("host", { version: "1", export: true });
    tell("ready", { version });
  };
  const give = (kind, detail) =>
    canvas.dispatchEvent(new CustomEvent(`${app}:${kind}`, { detail }));
  const hear = (kind, then) =>
    canvas.addEventListener(`${app}:${kind}`, ({ detail }) =>
      then(detail ?? {}),
    );

  hear("ready", (said) => ready(said.appVersion));
  hear("dirty", (said) => tell("dirty", { dirty: !!said.dirty }));
  hear("failed", (said) =>
    tell("failed", { error: String(said.error ?? ""), id: said.id }),
  );
  hear("save", ({ name, bytes, id, ...said }) =>
    tell("save", { name, id, as: !!said.saveAs, copy: !!said.export, bytes }, [
      bytes,
    ]),
  );

  if (!hosted) {
    // It says nothing itself: it's ready when it takes its "Loading…" away, and whether something
    // isn't saved is what it would say if the page were closed.
    addEventListener("DOMContentLoaded", () => {
      const loading = document.getElementById(`${app}_loading`);
      const watch = new MutationObserver(() => {
        if (loading.isConnected) return;
        watch.disconnect();
        requestAnimationFrame(() => requestAnimationFrame(() => ready()));
      });
      watch.observe(document.body, { childList: true });
    });
    let was = false;
    const look = () => {
      const leaving = new Event("beforeunload", { cancelable: true });
      window.dispatchEvent(leaving);
      if (leaving.defaultPrevented !== was)
        tell("dirty", { dirty: (was = leaving.defaultPrevented) });
    };
    for (const kind of ["pointerup", "keyup"])
      addEventListener(kind, () => setTimeout(look, 300), {
        capture: true,
        passive: true,
      });
  }

  // After each of these something else may be chosen in it.
  for (const kind of ["pointerup", "keyup"])
    addEventListener(kind, () => tell("touched"), {
      capture: true,
      passive: true,
    });

  /** A file, as if it had been pulled onto the editor. */
  const drop = (name, bytes) => {
    const dataTransfer = new DataTransfer();
    dataTransfer.items.add(new File([bytes], name));
    const at = { clientX: innerWidth / 2, clientY: innerHeight / 2 };
    for (const kind of ["dragenter", "dragover", "drop"])
      canvas.dispatchEvent(
        new DragEvent(kind, {
          dataTransfer,
          bubbles: true,
          cancelable: true,
          ...at,
        }),
      );
  };

  /** Keys, as if they had been pressed. */
  const press = (key, code, command) => {
    const mac = /Mac|iPhone|iPad/.test(navigator.platform);
    const held = command ? { metaKey: mac, ctrlKey: !mac } : {};
    for (const kind of ["keydown", "keyup"])
      document.activeElement.dispatchEvent(
        new KeyboardEvent(kind, {
          key,
          code,
          bubbles: true,
          cancelable: true,
          ...held,
        }),
      );
  };

  // It hears keys while its canvas has the keyboard, or the field it has him type into.
  addEventListener("focus", () => {
    if (document.activeElement === document.body) canvas.focus();
  });
  addEventListener("message", async (event) => {
    if (event.source !== around || event.origin !== location.origin) return;
    const { kind, ...said } = event.data ?? {};
    if (kind === "start") start(said);
    if (kind === "paint") paint(!!said.dark);
    if (kind === "open") {
      if (hosted) give("open", { name: said.name, bytes: said.bytes });
      else drop(said.name, said.bytes);
      canvas.focus();
    }
    if (kind === "saved") give("saved", { id: said.id });
    if (kind === "press") {
      canvas.focus();
      press(said.key, said.code, !!said.command);
    }
    if (kind === "ask") {
      const { id, method, params = {} } = said;
      // It looks at what it's asked when it draws, and it doesn't draw while nothing happens.
      const wake = setInterval(
        () => window.dispatchEvent(new Event("pageshow")),
        60,
      );
      try {
        if (!window[app]?.request) throw new Error(`${app} can't be asked`);
        tell("answer", {
          id,
          result: await window[app].request(method, params),
        });
      } catch (problem) {
        tell("answer", { id, error: String(problem?.message ?? problem) });
      } finally {
        clearInterval(wake);
      }
    }
  });
  tell("hello");
})();
