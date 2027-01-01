import type { CraftFont } from "@/lib/craft";

/** A font a file names that isn't there, and what it's shown in. */
export type Absent = { font: string; as?: string; url?: string };
/** What WordCraft says about one (`font.missing`). */
type Missing = {
  font: string;
  metricCompatible?: boolean;
  shownAs?: string[];
  download?: { url?: string };
};

const same = (one: string, other: string) =>
  one.localeCompare(other, undefined, { sensitivity: "accent" }) === 0;
export const fontNamed = (name: string, fonts: CraftFont[]) =>
  fonts.find((font) => same(font.name, name));

/** Which fonts of a file the editor hasn't got, and what stands in for each. */
export function namesIn(answer: unknown): Missing[] {
  const { missing } = (answer ?? {}) as { missing?: Missing[] };
  return Array.isArray(missing) ? missing : [];
}

/** Those the Mac hasn't got either, and that look different for it. */
export const absent = (missing: Missing[], fonts: CraftFont[]): Absent[] =>
  missing
    .filter((one) => !one.metricCompatible && !fontNamed(one.font, fonts))
    .map(({ font, shownAs, download }) => ({
      font,
      as: shownAs?.[0],
      url: download?.url,
    }));

/** What everybody knows from Office. */
const USUAL = [
  ...["Aptos", "Arial", "Calibri", "Cambria", "Courier New", "Garamond"],
  ...["Georgia", "Helvetica Neue", "Times New Roman", "Verdana"],
];
/** Each of these has a twin of the same width that the editors are given (server/app/craft). */
const TWINS = ["Arial", "Calibri", "Cambria", "Courier New", "Times New Roman"];

/** The fonts to choose from: the usual ones that are there, and one of each family on the Mac.
 * The others, "Avenir Next Medium", are found by typing. */
export function offered(fonts: CraftFont[]) {
  const usual = USUAL.filter(
    (name) => TWINS.includes(name) || fontNamed(name, fonts),
  );
  const first = new Map<string, string>();
  for (const { name, family } of fonts) {
    const key = family.toLowerCase();
    if (!first.has(key) || same(name, family)) first.set(key, name);
  }
  const all = [...first.values()].filter(
    (name) => !usual.some((one) => same(one, name)),
  );
  const named = new Set([...usual, ...all]);
  const kinds = fonts
    .map(({ name }) => name)
    .filter((name) => !named.has(name));
  const order = new Intl.Collator(undefined, { sensitivity: "base" }).compare;
  return { usual, all: all.sort(order), kinds: kinds.sort(order) };
}

/** The last ones he chose, for this browser. */
const KEPT = "aether-craft-fonts";
export function recentFonts(): string[] {
  try {
    const kept: unknown = JSON.parse(localStorage.getItem(KEPT) ?? "[]");
    return Array.isArray(kept)
      ? kept.filter((name) => typeof name === "string").slice(0, 4)
      : [];
  } catch {
    return [];
  }
}
export function keepFont(name: string) {
  const others = recentFonts().filter((one) => one !== name);
  try {
    localStorage.setItem(KEPT, JSON.stringify([name, ...others].slice(0, 4)));
  } catch {
    /* It's only for the order. */
  }
}

export const base64 = (bytes: ArrayBuffer) =>
  new Promise<string>((done, fail) => {
    const reader = new FileReader();
    reader.onload = () => done(String(reader.result).split(",", 2)[1]);
    reader.onerror = () => fail(reader.error);
    reader.readAsDataURL(new Blob([bytes]));
  });
