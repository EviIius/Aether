import type { FileDraft, FileResult } from "@/lib/file-drafts";

/* Invented pictures and papers for /design, drawn here: nothing is asked of the server. */

const svg = (inside: string, width: number, height: number) =>
  `data:image/svg+xml,${encodeURIComponent(
    `<svg xmlns="http://www.w3.org/2000/svg" width="${width}" height="${height}" viewBox="0 0 ${width} ${height}">${inside}</svg>`,
  )}`;

/** A shed in a garden by a lane, with a car. `light` is how bright the day is. */
const scene = (light: number, more = "") => {
  const at = (r: number, g: number, b: number) =>
    `rgb(${[r, g, b].map((one) => Math.min(255, Math.round(one * light))).join(" ")})`;
  return (
    `<rect width="1200" height="800" fill="${at(140, 178, 222)}"/>` +
    `<circle cx="980" cy="150" r="64" fill="${at(250, 232, 180)}"/>` +
    `<path d="M0 420 260 300l260 110 240-150 440 180v360H0Z" fill="${at(104, 138, 108)}"/>` +
    `<rect y="520" width="1200" height="280" fill="${at(126, 168, 92)}"/>` +
    `<path d="M0 690h1200v110H0Z" fill="${at(150, 146, 138)}"/>` +
    `<path d="M180 400 330 300l150 100v190H180Z" fill="${at(176, 74, 58)}"/>` +
    `<rect x="290" y="450" width="80" height="140" fill="${at(112, 66, 50)}"/>` +
    `<path d="M690 650c0-60 30-64 60-70l60-70h170l70 72c40 6 60 18 60 68v20H690Z" fill="${at(58, 92, 168)}"/>` +
    `<path d="M780 582l46-54h66v54ZM906 582v-54h62l46 54Z" fill="${at(196, 216, 232)}"/>` +
    `<circle cx="790" cy="672" r="36" fill="#26262a"/><circle cx="1030" cy="672" r="36" fill="#26262a"/>` +
    `<rect x="862" y="622" width="112" height="34" rx="4" fill="${at(240, 240, 232)}"/>` +
    `<text x="918" y="647" font-family="sans-serif" font-size="24" font-weight="700" text-anchor="middle" fill="#22344e">LRX 48</text>` +
    more
  );
};
const PLATE = `<rect x="856" y="616" width="124" height="46" fill="#000"/>`;
const CAR =
  `<g transform="translate(0 0)"><path d="M690 650c0-60 30-64 60-70l60-70h170l70 72c40 6 60 18 60 68v20H690Z" fill="#4470c6"/>` +
  `<path d="M780 582l46-54h66v54ZM906 582v-54h62l46 54Z" fill="#d8e6f2"/>` +
  `<circle cx="790" cy="672" r="36" fill="#26262a"/><circle cx="1030" cy="672" r="36" fill="#26262a"/></g>`;

/** A page with a heading and lines. Every `black` line is blacked out. */
const page = (head: string, lines: string[], black: number[] = [], foot = "") =>
  svg(
    `<rect width="612" height="792" fill="#fff"/><text x="72" y="110" font-family="sans-serif" font-size="26" font-weight="700" fill="#1d1d1f">${head}</text>` +
      lines
        .map((line, n) =>
          black.includes(n)
            ? `<rect x="72" y="${140 + n * 34}" width="220" height="22" fill="#000"/><text x="302" y="${157 + n * 34}" font-family="sans-serif" font-size="18" fill="#333">${line}</text>`
            : `<text x="72" y="${157 + n * 34}" font-family="sans-serif" font-size="18" fill="#333">${line}</text>`,
        )
        .join("") +
      (foot
        ? `<text x="306" y="756" font-family="sans-serif" font-size="14" text-anchor="middle" fill="#555">${foot}</text>`
        : ""),
    612,
    792,
  );

const PICTURES: Record<string, string> = {
  "design:garden": svg(scene(0.78), 1200, 800),
  "design:lighter": svg(scene(1.04, PLATE), 1200, 800),
  "design:cropped": svg(
    `<g transform="translate(-460 -120)">${scene(1.04, PLATE)}</g>`,
    680,
    680,
  ),
  "design:car": svg(`<g transform="translate(-620 -460)">${CAR}</g>`, 560, 300),
  "design:repairs:1": page(
    "Repairs",
    [
      "at 555-0100, north roof",
      "paid $420 on March 3",
      "Receipts: blue folder",
    ],
    [0, 1],
    "1",
  ),
  "design:repairs:2": page(
    "Shelf plan",
    ["counts the shelves", "Oak, 2 m, four of them"],
    [0],
    "2",
  ),
  "design:repairs:3": page("Map", ["The garden and the shed"], [], "3"),
  "design:merged:1": page("Rules", ["Bring tools back in a week"]),
  "design:merged:2": page("Repairs", ["The north roof, in March"]),
  "design:merged:3": page("Shelf plan", ["Oak, 2 m, four of them"]),
  "design:merged:4": svg(
    `<rect width="792" height="612" fill="#fff"/><g transform="translate(96 76) scale(.5 .575)">${scene(0.95)}</g>`,
    792,
    612,
  ),
};

/** In the place of `files.look`. */
export const look = (ref: string, _wide: number, { page: at = 0 } = {}) =>
  PICTURES[at ? `${ref}:${at}` : ref] ?? PICTURES[`${ref}:1`] ?? "";

const result = (patch: Partial<FileResult>): FileResult => ({
  ref: "design:lighter",
  name: "Lane.jpg",
  bytes: 2_412_000,
  same: true,
  fresh: false,
  width: 3600,
  height: 2400,
  still: true,
  count: 0,
  pages: [],
  note: "",
  ...patch,
});
const steps = (...texts: string[]) =>
  texts.map((text, index) => ({
    id: index + 1,
    kind: "change" as const,
    place: "",
    text,
  }));

/** A draft of steps in some state. */
export const stepped = (
  id: string,
  patch: Partial<FileDraft>,
  come: Partial<FileResult> = {},
): FileDraft => ({
  id: `design-steps-${id}`,
  ref: "design:garden",
  filename: "Lane.jpg",
  kind: "image",
  message_id: `message-design-steps-${id}`,
  status: "pending",
  changes: steps("Light and color by itself", "Black out the license plate"),
  effects: [],
  undoable: false,
  result: result(come),
  owned: false,
  made: "",
  made_name: "",
  went_on: false,
  created_at: "2027-01-01T19:00:00Z",
  updated_at: "2027-01-01T19:00:00Z",
  ...patch,
});

const PAPER = {
  ref: "design:repairs",
  name: "Repairs.pdf",
  bytes: 184_000,
  width: 0,
  height: 0,
  still: false,
};

export const STEPS: [string, string, FileDraft][] = [
  [
    "Waiting · a photo from the chat, to compare by pulling a line",
    "It's brighter now, with the license plate blacked out.",
    stepped("photo", {}),
  ],
  [
    "Waiting · cropped, one of his own files",
    "I've cropped it to a square around the car.",
    stepped(
      "cropped",
      {
        owned: true,
        filename: "Car.jpg",
        changes: steps(
          "Light and color by itself",
          "Black out the license plate",
          "Crop to the car (square): 1,360 × 1,360 pixels",
        ),
      },
      {
        ref: "design:cropped",
        name: "Car.jpg",
        width: 1360,
        height: 1360,
        still: false,
      },
    ),
  ],
  [
    "Waiting · without its background",
    "The car stands alone now, as a PNG you can put on anything.",
    stepped(
      "clear",
      { changes: steps("Take the background away") },
      {
        ref: "design:car",
        name: "Lane.png",
        width: 1680,
        height: 900,
        same: false,
        still: false,
      },
    ),
  ],
  [
    "Waiting · a PDF",
    "The empty page is gone, both names are blacked out, and the pages are numbered.",
    stepped(
      "paper",
      {
        kind: "pdf",
        filename: "Repairs.pdf",
        owned: true,
        changes: steps(
          "Delete page 3",
          "Black out “Avery Birch”, “Casey Brandt” and phone numbers (4 places)",
          "Number the pages, bottom",
        ),
      },
      {
        ...PAPER,
        count: 7,
        pages: [
          { n: 1, was: 1 },
          { n: 2, was: 2 },
          { n: 3, was: 4 },
        ],
        note: "It was signed digitally. A changed copy no longer carries a valid signature.",
      },
    ),
  ],
  [
    "Waiting · a new PDF out of several files",
    "All three are in one PDF now, with the photo at the end.",
    stepped(
      "merged",
      {
        kind: "pdf",
        filename: "Shed 2027.pdf",
        changes: steps(
          "Add “Rules.pdf”",
          "Add “Repairs.pdf”",
          "Add “Lane.jpg”",
        ),
      },
      {
        ...PAPER,
        ref: "design:merged",
        name: "Shed 2027.pdf",
        fresh: true,
        same: false,
        count: 4,
        pages: [{ n: 1 }, { n: 2 }, { n: 3 }, { n: 4 }],
      },
    ),
  ],
  [
    "Went on further below",
    "I've made it brighter.",
    stepped(
      "went-on",
      { went_on: true, changes: steps("Light and color by itself") },
      { name: "Lane in the morning.jpg" },
    ),
  ],
  [
    "Saved to Files, without one of the steps",
    "It's brighter now, with the license plate blacked out.",
    stepped("saved", {
      status: "applied",
      undoable: true,
      made: "design:lighter",
      made_name: "Lane 2.jpg",
      changes: steps(
        "Light and color by itself",
        "Black out the license plate",
        "Sharpen",
      ).map((change, index) => ({ ...change, applied: index < 2 })),
    }),
  ],
  [
    "Done to the file itself",
    "Page 3 is gone.",
    stepped(
      "done",
      {
        kind: "pdf",
        filename: "Repairs.pdf",
        ref: "design:repairs",
        owned: true,
        status: "applied",
        undoable: true,
        changes: steps("Delete page 3").map((change) => ({
          ...change,
          applied: true,
        })),
      },
      { ...PAPER, count: 3 },
    ),
  ],
  [
    "Saved to Files, and deleted there since",
    "It's brighter now.",
    stepped("gone", {
      status: "applied",
      undoable: true,
      made: "doc:gone",
      changes: steps("Light and color by itself").map((change) => ({
        ...change,
        applied: true,
      })),
    }),
  ],
];
