import {
  BookOpen,
  Eye,
  FileAudio,
  FileSpreadsheet,
  FileText,
  Presentation,
  Globe,
  Telescope,
  type LucideIcon,
} from "lucide-react";
import type { components } from "./api-types";

/** What one message is sent with, picked by name: @ in the message box, or the +. */
export type MessageTool = NonNullable<components["schemas"]["Send"]["tool"]>;

export const TOOLS: Record<
  MessageTool,
  {
    label: string;
    note: string;
    icon: LucideIcon;
    /** Other words people type for it. */
    words: string;
    /** In the empty message box once it's picked. */
    hint: string;
  }
> = {
  research: {
    label: "Deep research",
    note: "A report from many pages",
    icon: Telescope,
    words: "report investigate study web",
    hint: "What should it look into?",
  },
  search: {
    label: "Search",
    note: "Looks it up on the web first",
    icon: Globe,
    words: "web internet google lookup",
    hint: "What should it look up?",
  },
  library: {
    label: "Library",
    note: "Answers from your saved files",
    icon: BookOpen,
    words: "files documents knowledge",
    hint: "What do you want to know from your Library?",
  },
  recordings: {
    label: "Recordings",
    note: "Looks through your transcripts",
    icon: FileAudio,
    words: "meetings transcripts notes audio",
    hint: "What do you want to know from your recordings?",
  },
  watch: {
    label: "Watch",
    note: "Looks by itself, tells you when",
    icon: Eye,
    words: "monitor alert notify tell when price stock change",
    hint: "Tell me when… Add a link if there is one.",
  },
  word: {
    label: "Word document",
    note: "Answers with a Word file",
    icon: FileText,
    words: "docx doc write file",
    hint: "What should the document say?",
  },
  excel: {
    label: "Spreadsheet",
    note: "Answers with an Excel file",
    icon: FileSpreadsheet,
    words: "excel xlsx table sheet",
    hint: "What should the spreadsheet hold?",
  },
  powerpoint: {
    label: "Presentation",
    note: "Answers with PowerPoint slides",
    icon: Presentation,
    words: "powerpoint pptx slides deck slideshow",
    hint: "What should the slides be about?",
  },
};

export type AtWord = { start: number; end: number; query: string };

/** The "@…" being typed right before the caret, at the start of a word: nothing inside an
 * address, and at most one space, so "@deep re" is one name. */
export function atWord(text: string, caret: number): AtWord | null {
  const found = /(?:^|[\s(])@([^\s@]{0,40}(?: [^\s@]{0,24})?)$/.exec(
    text.slice(0, caret),
  );
  if (!found) return null;
  const query = found[1]!;
  return { start: caret - query.length - 1, end: caret, query };
}

/** The text without the "@…" that was just used, and where the caret goes. */
export function withoutAt(text: string, at: AtWord): [string, number] {
  const before = text.slice(0, at.start);
  const after = text.slice(at.end);
  // One space where there were two.
  const joined =
    (/\s$/.test(before) || !before) && after.startsWith(" ")
      ? after.slice(1)
      : after;
  return [before + joined, before.length];
}

const LED = new RegExp(
  `^\\s*@(${Object.values(TOOLS)
    .map((tool) => tool.label)
    .join("|")})(?![\\w'’-])[\\s:,.]*`,
  "i",
);

/** A message typed as "@Watch the ferry times": the tool it names, and the rest. */
export function ledBy(
  text: string,
): { tool: MessageTool; text: string } | null {
  const lead = LED.exec(text);
  const rest = lead && text.slice(lead[0].length);
  const name = lead?.[1]!.toLowerCase();
  const tool = (Object.keys(TOOLS) as MessageTool[]).find(
    (id) => TOOLS[id].label.toLowerCase() === name,
  );
  return tool && rest?.trim() ? { tool, text: rest } : null;
}

/** Those whose name or other words start with every word typed, best first; all of them,
 * in their order, before anything is. */
export function named<T extends { label: string; words?: string }>(
  items: T[],
  query: string,
): T[] {
  const typed = query.toLowerCase().split(/\s+/).filter(Boolean);
  if (!typed.length) return items;
  return items
    .flatMap((item, order) => {
      const label = item.label.toLowerCase();
      const words = label.split(/[\s._-]+/);
      const more = (item.words ?? "").toLowerCase().split(/\s+/);
      const fits = typed.map((part) =>
        label.startsWith(part) || words.some((w) => w.startsWith(part))
          ? 2
          : more.some((w) => w.startsWith(part))
            ? 1
            : 0,
      );
      if (fits.includes(0)) return [];
      const rank =
        (label.startsWith(typed.join(" ")) ? 10 : 0) + Math.min(...fits);
      return [{ item, rank, order }];
    })
    .sort((a, b) => b.rank - a.rank || a.order - b.order)
    .map(({ item }) => item);
}

/** What was picked for a message that isn't sent yet, by chat: like the words in the box,
 * it's still there when you come back. */
export const toolDrafts = new Map<string, MessageTool>();
