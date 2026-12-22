import type { Message } from "./api";
import type { components } from "./api-types";
import { took } from "./work";

/* Deep research, in words: what each question is at, what the whole is at, and one line for
   when it's done. The steps themselves are the server's (server/app/research). */

export type Research = components["schemas"]["ResearchInfo"];
export type ResearchQuestion = components["schemas"]["ResearchQuestion"];
export type ResearchChange = components["schemas"]["ResearchPlan"];
export type Depth = NonNullable<Research["depth"]>;

/** How long each takes with Qwen4 on this Mac, roughly. */
export const DEPTHS: { value: Depth; label: string; note: string }[] = [
  { value: "quick", label: "Quick", note: "About 2 minutes" },
  { value: "standard", label: "Standard", note: "About 5 minutes" },
  { value: "thorough", label: "Thorough", note: "About 12 minutes" },
];
/** The server takes this many questions at most. */
export const MOST_QUESTIONS = 10;

const count = (n: number, one: string, many = `${one}s`) =>
  `${n} ${n === 1 ? one : many}`;

export const questionsOf = (info: Research) => info.questions ?? [];

/** Before the report's first word: the card is open and shows the questions. */
export const looking = (info: Research, written: boolean) =>
  ["planned", "looking", "checking"].includes(info.state ?? "planning") ||
  (info.state === "writing" && !written);

/** What the whole thing is at, for its live line. */
export function researchNow(info: Research): string {
  const questions = questionsOf(info);
  const done = questions.filter((q) => q.state === "done").length;
  switch (info.state) {
    case "planned":
      return "Here’s the plan";
    case "looking":
      return done
        ? `${done} of ${count(questions.length, "question")} done`
        : `Looking into ${count(questions.length, "question")}`;
    case "checking":
      return "Looking for what’s still missing";
    case "writing":
      return "Writing the report";
    case "done":
      return "Finishing";
    case "proving":
      return `Checking ${count(info.checked ?? 0, "statement")} against ${info.checked === 1 ? "its" : "their"} sources`;
    default:
      return "Planning the research";
  }
}

/** Under a question while it's looked into. */
export function questionNow(question: ResearchQuestion): string {
  switch (question.state) {
    case "searching":
      return "Searching";
    case "reading":
      return question.pages
        ? `Reading · ${count(question.pages, "page")}`
        : "Reading";
    case "noting":
      return `Taking notes from ${count(question.pages ?? 0, "page")}`;
    case "skipped":
      return "Not looked into";
    default:
      return "";
  }
}

const span = (info: Research) => {
  const from = Date.parse(info.started_at ?? "");
  const to = Date.parse(info.finished_at ?? "");
  return to > from ? took(to - from) : "";
};

/** One line over the report, or for a run that ended before it had one. */
export function researchSummary(
  info: Research,
  status: Message["status"],
): string {
  const pages = info.pages ?? 0;
  if (status !== "complete") {
    if (!info.started_at) return "Stopped before the research began";
    return pages
      ? `Stopped after ${count(pages, "page")}`
      : "Stopped before it had read anything";
  }
  // Short: on a phone it shares the line with the report's contents.
  const time = span(info);
  return `Read ${count(pages, "page")}${time && ` in ${time}`}`;
}

/** What the check found, for the details. */
export function checkedSummary(info: Research): string {
  if (!info.checked) return "";
  const checked = `${count(info.checked, "statement")} checked against ${info.checked === 1 ? "its" : "their"} sources`;
  return info.corrected ? `${checked}, ${info.corrected} corrected` : checked;
}

/** How far it is, from 0 to 1: the questions are most of the way. */
export function progress(info: Research): number {
  const questions = questionsOf(info);
  if (info.state === "planned" || !questions.length) return 0;
  const parts = { waiting: 0, searching: 0.15, reading: 0.4, noting: 0.75 };
  const total = questions.reduce(
    (sum, q) =>
      sum + (parts[q.state as keyof typeof parts] ?? (q.state ? 1 : 0)),
    0,
  );
  const at = 0.04 + 0.9 * (total / questions.length);
  if (info.state === "writing") return 0.97;
  return info.state === "checking" ? Math.min(at, 0.9) : at;
}

/** The headings of a report, for its contents: the words, without Markdown. */
export function headings(text: string): string[] {
  let fenced = false;
  return text.split("\n").flatMap((line) => {
    if (/^\s*(```|~~~)/.test(line)) fenced = !fenced;
    const found = fenced ? null : /^##\s+(.+?)\s*#*$/.exec(line);
    return found
      ? [
          found[1]!
            .replace(/\[(\d+)\]/g, "")
            .replace(/\[([^\]]+)\]\([^)]*\)/g, "$1")
            .replace(/[*_`]+/g, "")
            .trim(),
        ]
      : [];
  });
}
