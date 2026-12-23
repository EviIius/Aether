/** Drafted flows: the ```flow lines a model writes, read exactly as the server reads them
 * for Word (server/app/office/flows.py; both run flows.fixtures.json). */

export type FlowKind = "steps" | "compare" | "timeline" | "groups" | "hub";
export type Tone = "blue" | "green" | "purple" | "amber" | "red" | "grey";

export type FlowItem = {
  text: string;
  label: string;
  color: Tone | "";
  period: string;
  lane: string;
  /** Bullets indented under the item, listed inside its box. */
  points: string[];
};
export type FlowSection = {
  name: string;
  color: Tone | "";
  items: FlowItem[];
};
export type Flow = {
  kind: FlowKind;
  title: string;
  caption: string;
  sections: FlowSection[];
  notes: string[];
  top: string;
  bottom: string;
  center: string;
  lanes: FlowSection[];
};

const KINDS: FlowKind[] = ["steps", "compare", "timeline", "groups", "hub"];
const COLORS: Tone[] = ["blue", "green", "purple", "amber", "red", "grey"];
const ALIASES: Record<string, Tone> = {
  yellow: "amber",
  gold: "amber",
  orange: "amber",
  gray: "grey",
  violet: "purple",
  navy: "blue",
  teal: "green",
};
export const ROW_TONES: Tone[] = [
  "red",
  "green",
  "blue",
  "purple",
  "amber",
  "grey",
];
export const LIMITS = {
  sections: 8,
  items: 12,
  total: 48,
  text: 240,
  label: 48,
  points: 6,
  point: 160,
};
const KEYS = [
  "type",
  "kind",
  "title",
  "caption",
  "note",
  "top",
  "bottom",
  "center",
  "hub",
  "lanes",
];
const COLOR_TAG = new RegExp(
  `\\s*\\((${[...COLORS, ...Object.keys(ALIASES)].join("|")})\\)\\s*$`,
  "i",
);
const BULLET = /^(?:[-*•]|\d{1,2}[.)])\s+/;

function tone(name: string): Tone | "" {
  const value = name.trim().toLowerCase();
  return (COLORS as string[]).includes(value)
    ? (value as Tone)
    : (ALIASES[value] ?? "");
}

function colored(text: string): [string, Tone | ""] {
  const match = COLOR_TAG.exec(text);
  if (!match) return [text.trim(), ""];
  return [text.slice(0, match.index).trim(), tone(match[1]!)];
}

function clip(text: string, limit = LIMITS.text): string {
  // Python's " ".join(text.split(" ")) leaves runs of spaces as they are; so does this.
  const value = text.replaceAll("\\n", "\n").trim();
  return value.length <= limit
    ? value
    : value.slice(0, limit - 1).trimEnd() + "…";
}

/** A box's words start with a capital, however the model wrote them; "iPhone" stays. */
export function sentence(text: string): string {
  const [first = ""] = text.split(/\s/, 1);
  return first === first.toLowerCase()
    ? text.charAt(0).toUpperCase() + text.slice(1)
    : text;
}

function itemOf(raw: string, kind: string): FlowItem {
  const [text, color] = colored(raw);
  if (kind === "timeline" && text.includes("|")) {
    const parts = text.split("|").map((part) => part.trim());
    const period = parts[0]!;
    const lane = parts.length > 2 ? parts[1]! : "";
    const [body, inner] = colored(
      (parts.length > 2 ? parts.slice(2) : parts.slice(1)).join(" | "),
    );
    return {
      text: clip(body),
      label: "",
      color: color || inner,
      period: clip(period, 32),
      lane: clip(lane, LIMITS.label),
      points: [],
    };
  }
  const at = text.indexOf(":");
  if (at > 0) {
    const label = text.slice(0, at);
    const rest = text.slice(at + 1).trim();
    if (rest && label.length <= LIMITS.label && !label.includes("|")) {
      const [name, inner] = colored(label);
      return {
        text: clip(rest),
        label: clip(name, LIMITS.label),
        color: color || inner,
        period: "",
        lane: "",
        points: [],
      };
    }
  }
  return {
    text: clip(text),
    label: "",
    color,
    period: "",
    lane: "",
    points: [],
  };
}

/** A bullet that names a row or column with a color ("Before (red):", "After (green):
 * online form"): its name, color and any text after the colon. */
function opener(raw: string): [string, Tone, string] | null {
  const text = raw.trim();
  const at = text.indexOf(":");
  if (at < 0) return null;
  const label = text.slice(0, at);
  if (label.includes("|")) return null;
  const [name, color] = colored(label);
  if (!color || !name.length || name.length > LIMITS.label) return null;
  return [name, color, text.slice(at + 1).trim()];
}

const blank = (name = "", color: Tone | "" = ""): FlowSection => ({
  name,
  color,
  items: [],
});

export function parseFlow(source: string): Flow | null {
  const settings: Record<string, string> = {};
  const notes: string[] = [];
  let sections: FlowSection[] = [];
  const raw = source.replaceAll("\r", "").replaceAll("\t", "    ").split("\n");
  const lines = raw.map((line) => line.trim());
  const declared =
    lines
      .find((line) => /^(type|kind):/i.test(line))
      ?.split(":")
      .slice(1)
      .join(":")
      .trim()
      .toLowerCase() ?? "";
  let kind: string = (KINDS as string[]).includes(declared) ? declared : "";
  // The item an indented bullet belongs to.
  let current: FlowItem | null = null;
  // A compare's rows (a groups' columns) are opened by "Before (red):" lines. Models often
  // write them as bullets ("- Before (red): paper forms"); until a real opener line is
  // seen, a colored bullet like that opens the row instead of being one of its steps.
  let openers = kind === "compare" || kind === "groups";
  // Under a bulleted opener with no text, indented bullets are its items.
  let bare = false;
  const add = (item: FlowItem): FlowItem | null => {
    if (!sections.length) sections.push(blank());
    const last = sections[sections.length - 1]!;
    if (last.items.length >= LIMITS.items) return null;
    last.items.push(item);
    return item;
  };
  lines.forEach((line, index) => {
    if (!line) return;
    const original = raw[index]!;
    const bullet = BULLET.exec(line);
    const indent = original.length - original.trimStart().length;
    if (bullet && indent >= 2 && bare) {
      add(itemOf(line.slice(bullet[0].length), kind));
      return;
    }
    bare = false;
    if (bullet && indent >= 2 && current) {
      if (current.points.length < LIMITS.points)
        current.points.push(clip(line.slice(bullet[0].length), LIMITS.point));
      return;
    }
    if (bullet) {
      const opened = openers ? opener(line.slice(bullet[0].length)) : null;
      if (!opened) {
        current = add(itemOf(line.slice(bullet[0].length), kind));
        return;
      }
      const [name, color, rest] = opened;
      current = null;
      if (sections.length < LIMITS.sections) {
        sections.push(blank(clip(name, LIMITS.label), color));
        if (rest)
          current = add({
            text: clip(rest),
            label: "",
            color: "",
            period: "",
            lane: "",
            points: [],
          });
        else bare = true;
      }
      return;
    }
    current = null;
    const at = line.indexOf(":");
    if (at >= 0) {
      const key = line.slice(0, at).trim().toLowerCase();
      const value = line.slice(at + 1).trim();
      if (KEYS.includes(key) && value) {
        if (key === "note") notes.push(clip(value));
        else if (!(key in settings)) settings[key] = value;
        return;
      }
    }
    if (line.endsWith(":") && line.length <= LIMITS.label + 12) {
      openers = false; // Real opener lines: bullets are steps again.
      if (sections.length < LIMITS.sections) {
        const [name, color] = colored(line.slice(0, -1));
        sections.push(blank(clip(name, LIMITS.label), color));
      }
      return;
    }
    current = add(itemOf(line, kind));
  });
  sections = sections.filter((section) => section.items.length);
  let total = 0;
  for (const section of sections) {
    section.items = section.items.slice(0, Math.max(0, LIMITS.total - total));
    total += section.items.length;
  }
  sections = sections.filter((section) => section.items.length);
  const center = settings.center || settings.hub || "";
  const all = () => sections.flatMap((section) => section.items);
  if (!kind) {
    if (all().some((item) => item.period || item.text.includes("|")))
      kind = "timeline";
    else if (center) kind = "hub";
    else if (settings.top || settings.bottom) kind = "groups";
    else if (sections.length > 1) kind = "compare";
    else kind = "steps";
  }
  if (kind === "timeline")
    for (const section of sections)
      section.items = section.items.map((item) =>
        item.period
          ? item
          : {
              ...itemOf(
                item.label ? `${item.label}: ${item.text}` : item.text,
                "timeline",
              ),
              points: item.points,
            },
      );
  const flow: Flow = {
    kind: kind as FlowKind,
    title: clip(settings.title ?? "", 160),
    caption: clip(settings.caption ?? "", 200),
    sections,
    notes: notes.slice(0, 4),
    top: clip(settings.top ?? ""),
    bottom: clip(settings.bottom ?? ""),
    center: clip(center),
    lanes: [],
  };
  if (kind === "timeline") {
    flow.lanes = (settings.lanes ?? "")
      .split(",")
      .filter((part) => part.trim())
      .map((part) => {
        const [name, color] = colored(part);
        return blank(clip(name, LIMITS.label), color);
      })
      .slice(0, 4);
    for (const item of all())
      if (
        item.lane &&
        !flow.lanes.some(
          (lane) => lane.name.toLowerCase() === item.lane.toLowerCase(),
        ) &&
        flow.lanes.length < 4
      )
        flow.lanes.push(blank(item.lane));
    if (!flow.lanes.length) flow.lanes = [blank()];
  }
  if (kind === "steps" && sections.length > 1) {
    // Steps are one row: sections become the steps' labels.
    flow.sections = [
      {
        ...blank(),
        items: sections.flatMap((section) =>
          section.items.map((item) => ({
            ...item,
            label: item.label || section.name,
            color: item.color || section.color,
          })),
        ),
      },
    ];
  }
  if (!flowItems(flow).length && !flow.center && !flow.top) return null;
  return flow;
}

export const flowItems = (flow: Flow) =>
  flow.sections.flatMap((section) => section.items);

export function periods(flow: Flow): string[] {
  const seen: string[] = [];
  for (const item of flowItems(flow)) {
    const period = item.period || "—";
    if (!seen.includes(period) && seen.length < 8) seen.push(period);
  }
  return seen;
}

export function laneOf(flow: Flow, item: FlowItem): number {
  const index = flow.lanes.findIndex(
    (lane) => lane.name.toLowerCase() === item.lane.toLowerCase(),
  );
  return Math.max(0, index);
}

export const laneTone = (flow: Flow, index: number): Tone =>
  flow.lanes[index]?.color || ROW_TONES[index % ROW_TONES.length]!;

export const sectionTone = (
  section: FlowSection,
  index: number,
  fallback: Tone | "" = "",
): Tone => section.color || fallback || ROW_TONES[index % ROW_TONES.length]!;

/** A figure's caption when the model gave none: what the flow is about, briefly. */
export function defaultCaption(flow: Flow): string {
  let caption = flow.caption || flow.title;
  if (!caption) {
    const items = flowItems(flow);
    if (flow.kind === "steps" && items.length && items.every((i) => i.label))
      caption = items.map((i) => i.label).join(" → ");
    else if (flow.kind === "compare")
      caption = flow.sections
        .map((s) => s.name)
        .filter(Boolean)
        .join(" and ");
    else if (flow.kind === "timeline" && items.length) {
      const spans = periods(flow);
      caption =
        spans.length === 1 ? spans[0]! : `${spans[0]} to ${spans.at(-1)}`;
    } else if (flow.kind === "groups")
      caption =
        flow.top ||
        flow.sections
          .map((s) => s.name)
          .filter(Boolean)
          .join(" / ");
    else if (flow.kind === "hub") caption = flow.center;
    caption = caption || (items[0] ? items[0].label || items[0].text : "");
  }
  caption = caption.replace(/^\s*figure\s+\d+[.:]\s*/i, "");
  return clip(caption || "Flow", 120);
}
