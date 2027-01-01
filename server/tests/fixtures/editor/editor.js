// A small editor for the browser tests. It does what Aether relies on in the real ones, in the
// same words (server/app/craft/frame.js): it's given files with an event on its canvas and hands
// them back with another. What's typed goes to the top of a Word file. It can't keep charts.

const utf8 = new TextDecoder();
const bytesOf = (text) => new TextEncoder().encode(text);

async function inflate(bytes) {
  const out = new Blob([bytes]).stream().pipeThrough(new DecompressionStream("deflate-raw"));
  return new Uint8Array(await new Response(out).arrayBuffer());
}

/** The files in a zip. */
async function unzip(buffer) {
  const view = new DataView(buffer);
  let end = buffer.byteLength - 22;
  while (view.getUint32(end, true) !== 0x06054b50) end--;
  const files = new Map();
  let at = view.getUint32(end + 16, true);
  for (let left = view.getUint16(end + 10, true); left > 0; left--) {
    const [packed, size, name, extra, comment] = [10, 20, 28, 30, 32].map((place) =>
      place === 20 ? view.getUint32(at + 20, true) : view.getUint16(at + place, true),
    );
    const from = view.getUint32(at + 42, true);
    const path = utf8.decode(new Uint8Array(buffer, at + 46, name));
    const inside =
      from + 30 + view.getUint16(from + 26, true) + view.getUint16(from + 28, true);
    const bytes = new Uint8Array(buffer, inside, size);
    files.set(path, packed ? await inflate(bytes) : bytes);
    at += 46 + name + extra + comment;
  }
  return files;
}

const TABLE = Array.from({ length: 256 }, (_, n) => {
  for (let k = 0; k < 8; k++) n = n & 1 ? 0xedb88320 ^ (n >>> 1) : n >>> 1;
  return n >>> 0;
});
const check = (bytes) => {
  let sum = 0xffffffff;
  for (const byte of bytes) sum = TABLE[(sum ^ byte) & 255] ^ (sum >>> 8);
  return (sum ^ 0xffffffff) >>> 0;
};

/** A zip of files that aren't packed. */
function zip(files) {
  const parts = [];
  const listed = [];
  let at = 0;
  const put = (numbers) => {
    const view = new DataView(new ArrayBuffer(numbers.reduce((sum, [, size]) => sum + size, 0)));
    let to = 0;
    for (const [value, size] of numbers) {
      if (size === 4) view.setUint32(to, value, true);
      else view.setUint16(to, value, true);
      to += size;
    }
    return new Uint8Array(view.buffer);
  };
  for (const [path, bytes] of files) {
    const name = bytesOf(path);
    const about = [
      ...[[20, 2], [0x800, 2], [0, 2], [0, 2], [0x21, 2]],
      ...[[check(bytes), 4], [bytes.length, 4], [bytes.length, 4], [name.length, 2], [0, 2]],
    ];
    parts.push(put([[0x04034b50, 4], ...about]), name, bytes);
    listed.push(
      put([[0x02014b50, 4], [20, 2], ...about, [0, 2], [0, 2], [0, 2], [0, 4], [at, 4]]),
      name,
    );
    at += 30 + name.length + bytes.length;
  }
  const size = listed.reduce((sum, part) => sum + part.length, 0);
  const count = files.size;
  const end = put([
    ...[[0x06054b50, 4], [0, 2], [0, 2], [count, 2], [count, 2], [size, 4], [at, 4], [0, 2]],
  ]);
  return new Blob([...parts, ...listed, end]).arrayBuffer();
}

const BODY = "word/document.xml";
const CHART = /<w:r>(?:(?!<\/w:r>).)*?<c:chart\b.*?<\/w:r>/gs;

export default async function start(program) {
  const canvas = document.querySelector("canvas");
  // It's large in the real ones, and comes from the page around it.
  const { length } = new Uint8Array(await (await fetch(program)).arrayBuffer());
  if (length !== 64) throw new Error(`There are ${length} bytes of it.`);

  const state = { name: "", file: null, typed: "", font: "Calibri", fonts: [], dark: false };
  window.__editor = state; // For the tests.
  const shade = matchMedia("(prefers-color-scheme: dark)");
  const draw = () => {
    state.dark = shade.matches;
    canvas.width = innerWidth;
    canvas.height = innerHeight;
    const paper = canvas.getContext("2d");
    paper.fillStyle = state.dark ? "#222" : "#eee";
    paper.fillRect(0, 0, canvas.width, canvas.height);
    paper.fillStyle = state.dark ? "#eee" : "#222";
    paper.font = "20px sans-serif";
    paper.fillText(`${state.name}: ${state.typed}`, 40, 60);
  };
  shade.addEventListener("change", draw);
  const say = (kind, detail) =>
    canvas.dispatchEvent(new CustomEvent(`wordcraft:${kind}`, { detail }));

  async function save(more = {}) {
    if (!state.file) return;
    const files = await unzip(state.file);
    const mark = state.font.replace(/[<&"]/g, "");
    const words = state.typed.replace(/&/g, "&amp;").replace(/</g, "&lt;");
    const run = `<w:r><w:rPr><w:rFonts w:ascii="${mark}" w:hAnsi="${mark}"/></w:rPr><w:t>${words}</w:t></w:r>`;
    const body = utf8.decode(files.get(BODY)).replace(CHART, "");
    files.set(
      BODY,
      bytesOf(words ? body.replace("<w:body>", `<w:body><w:p>${run}</w:p>`) : body),
    );
    say("save", { name: state.name, bytes: await zip(files), ...more });
    say("dirty", { dirty: false });
  }

  const commands = {
    "file.save": () => save(),
    "file.saveAs": () => save({ saveAs: true }),
    "file.exportPdf": () =>
      say("save", { name: "From here.pdf", export: true, bytes: bytesOf("%PDF-1.4").buffer }),
    "format.state": () => ({ font: state.font }),
    "format.font": ({ name }) => void (state.font = name),
    "font.missing": () => ({
      missing: [
        { font: "Calibri", metricCompatible: true, shownAs: ["Carlito"] },
        { font: "Aptos", metricCompatible: false, shownAs: ["Inter"] },
      ],
    }),
  };
  window.wordcraft = {
    request: async (method, { command, params = {} }) => {
      if (method !== "engine.execute" || !commands[command]) throw new Error(`No ${command}`);
      return (await commands[command](params)) ?? null;
    },
  };
  canvas.addEventListener("wordcraft:open", ({ detail: { name, bytes } }) => {
    if (/\.(?:ttf|ttc|otf)$/.test(name)) return void state.fonts.push(name);
    if (name.startsWith("Broken")) return say("failed", { error: "It isn't a document." });
    Object.assign(state, { name, file: bytes, typed: "" });
    draw();
  });
  canvas.addEventListener("keydown", ({ key }) => {
    if (key.length !== 1) return;
    state.typed += key;
    localStorage.setItem("typed", String(state.typed.length));
    draw();
    say("dirty", { dirty: true });
  });
  document.getElementById("wordcraft_loading").remove();
  say("ready", { appVersion: "0" });
}
