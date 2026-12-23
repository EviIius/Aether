import type { Source } from "./api";
import { meetingName } from "./meetings";

/** Sites whose pages seldom say their name the way people do. */
const KNOWN: Record<string, string> = {
  "apnews.com": "AP News",
  "bbc.co.uk": "BBC",
  "bbc.com": "BBC",
  "cnn.com": "CNN",
  "github.com": "GitHub",
  "npr.org": "NPR",
  "nytimes.com": "NYTimes",
  "reddit.com": "Reddit",
  "stackoverflow.com": "Stack Overflow",
  "wikipedia.org": "Wikipedia",
  "wsj.com": "WSJ",
  "x.com": "X",
  "youtube.com": "YouTube",
};
const LONGEST = 24;

/** "en.wikipedia.org" → "wikipedia.org", "news.bbc.co.uk" → "bbc.co.uk". */
export function site(domain: string) {
  const parts = domain
    .toLowerCase()
    .replace(/^www\./, "")
    .split(".");
  const short =
    parts.length > 2 &&
    parts.at(-1)!.length === 2 &&
    /^(?:ac|co|com|edu|gov|net|org)$/.test(parts.at(-2)!);
  return parts.slice(short ? -3 : -2).join(".");
}

/** Something of his own, not a page: a file, or a recording. */
export const own = (source: Pick<Source, "kind">) =>
  source.kind === "document" || source.kind === "recording";

const squash = (text: string) =>
  text
    .normalize("NFKD")
    .toLowerCase()
    .replace(/[^a-z0-9]/g, "");

/** What people call a source: "Stock Analysis", "WTOP News", "reginfo.gov"; a file by its
 * name, and a recording by its meeting, "Storage sync 3" of "Storage sync 3: The Bill". */
export function sourceName(
  source: Pick<Source, "domain" | "kind" | "title"> & { site_name?: string },
) {
  if (source.kind === "document") return source.title || "Your file";
  if (source.kind === "recording")
    return meetingName(source.title) || "Your recording";
  const address = site(source.domain);
  if (KNOWN[address]) return KNOWN[address];
  const given = source.site_name?.trim() ?? "";
  if (given && given.length <= LONGEST && !/^[\w-]+(?:\.[\w-]+)+$/.test(given))
    return given;
  // "Nasdaq 100 today | Stock Analysis": the part of the title that is the address in words.
  const label = address.split(".")[0]!;
  const named = source.title
    .split(/\s[|–—·:-]\s|\s*\|\s*/)
    .map((part) => part.trim())
    .find((part) => {
      const name = squash(part);
      return (
        part.length <= Math.min(LONGEST, label.length + 10) &&
        (name === label || (label.length > 3 && name.includes(label)))
      );
    });
  return named ?? address;
}

/** A source's title without the site's name at its end, which stands above it already. */
export function sourceTitle(
  source: Pick<Source, "domain" | "kind" | "title"> & { site_name?: string },
) {
  const parts = source.title.split(/\s+[|–—·-]\s+/);
  if (own(source) || parts.length < 2) return source.title;
  const end = squash(parts.at(-1)!);
  const names = [sourceName(source), site(source.domain).split(".")[0]!];
  return names.some((name) => squash(name) === end)
    ? source.title
        .slice(0, source.title.lastIndexOf(parts.at(-1)!))
        .replace(/[\s|–—·-]+$/, "")
    : source.title;
}

/** "Dec 21", with the year when it isn't this one; nothing for what isn't a date. */
export function sourceDate(value?: string | null, today = new Date()) {
  if (!value) return "";
  const day = /^(\d{4})-(\d{2})-(\d{2})/.exec(value);
  const date = day
    ? new Date(Number(day[1]), Number(day[2]) - 1, Number(day[3]))
    : new Date(value);
  if (Number.isNaN(date.getTime()) || date.getFullYear() < 1980) return "";
  return date.toLocaleDateString(undefined, {
    month: "short",
    day: "numeric",
    ...(date.getFullYear() !== today.getFullYear() && { year: "numeric" }),
  });
}
