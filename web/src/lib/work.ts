import type { AgentStep, Message, WebRead } from "./api";
import { LOOKS } from "./file-drafts";

/* How an answer came about: its paragraphs, and between them the stretches of thinking and
   steps that led to the next one. Each stretch shows as one line (WorkGroup.tsx). */

export type Thought = {
  kind: "thought";
  text: string;
  ms: number | null;
  live: boolean;
  /** What a close reading put down (Findings.tsx), rather than what it thought. */
  findings?: boolean;
};
export type Tool = { kind: "step"; step: AgentStep };
export type WorkItem = Thought | Tool;
export type Block =
  | { kind: "text"; key: string; text: string }
  | { kind: "work"; key: string; items: WorkItem[]; live: boolean };

/** The server counts characters, JavaScript counts an emoji as two. */
function units(text: string): (count: number) => number {
  if (!/[\ud800-\udbff]/.test(text)) return (count) => count;
  return (count) => {
    let index = 0;
    for (let n = 0; n < count && index < text.length; n++)
      index += text.codePointAt(index)! > 0xffff ? 2 : 1;
    return index;
  };
}

/** The paragraph break a step belongs to. Answers written before the server kept steps in
 * place can be a few characters off; with no break nearby the step counts as the start. */
const NEAR = 80;
function breakAt(text: string, at: number) {
  if (at <= 0) return 0;
  if (at >= text.length || text.startsWith("\n\n", at)) return at;
  const before = text.lastIndexOf("\n\n", at);
  const next = text.indexOf("\n\n", at);
  const after = next < 0 ? text.length : next;
  const near = before > 0 && at - before <= after - at ? before : after;
  return Math.abs(near - at) <= NEAR ? near : 0;
}

/** Search before an answer (models without tools): its queries and pages, as steps. */
function searched(message: Message, reads: WebRead[]): AgentStep[] {
  const step = (patch: Partial<AgentStep>): AgentStep => ({
    tool: "web_search",
    kind: "search",
    label: "Searched the web",
    detail: "",
    status: "done",
    result: "",
    offset: 0,
    sources: [],
    ...patch,
  });
  const { library, web } = message;
  if (library?.status === "used")
    return (library.queries?.length ? library.queries : [""]).map((detail) =>
      step({
        tool: "library_search",
        kind: "library",
        label: "Searched your Library",
        detail,
        result: library.source_count
          ? `${library.passage_count} passages from ${library.source_count} ${library.source_count === 1 ? "file" : "files"}`
          : "",
      }),
    );
  if (web?.status !== "used" && !web?.queries?.length) return [];
  return [
    ...(web.queries ?? []).map((detail) => step({ detail })),
    ...reads.map((read) =>
      step({
        tool: "read_page",
        kind: "read",
        label: "Read a page",
        detail: read.url,
        status: read.status === "failed" ? "failed" : "done",
        result: read.reason ?? "",
      }),
    ),
  ];
}

export function answerBlocks(message: Message, reads: WebRead[] = []): Block[] {
  const text = message.content;
  const reasoning = message.reasoning ?? "";
  const streaming = message.status === "streaming";
  const steps = message.agent?.steps ?? [];
  const thoughts = message.agent?.thoughts ?? [];
  const at = units(text);
  const marks: { at: number; item: WorkItem }[] = [];
  if (!steps.length)
    for (const step of searched(message, reads))
      marks.push({ at: 0, item: { kind: "step", step } });
  if (thoughts.length) {
    const start = units(reasoning);
    let next = 0;
    for (let n = 0; n <= steps.length; n++) {
      for (; (thoughts[next]?.step ?? Infinity) <= n; next++) {
        const thought = thoughts[next]!;
        const until = thoughts[next + 1];
        const words = reasoning
          .slice(
            start(thought.start ?? 0),
            until ? start(until.start ?? 0) : undefined,
          )
          .trim();
        const live = streaming && thought.ms == null;
        if (words || live)
          marks.push({
            at: at(thought.offset ?? 0),
            item: {
              kind: "thought",
              text: words,
              ms: thought.ms ?? null,
              live,
              ...(thought.findings && { findings: true }),
            },
          });
      }
      if (steps[n])
        marks.push({
          at: at(steps[n].offset ?? 0),
          item: { kind: "step", step: steps[n] },
        });
    }
  } else {
    if (reasoning.trim())
      marks.push({
        at: 0,
        item: {
          kind: "thought",
          text: reasoning.trim(),
          ms: message.stats?.reasoning_ms ?? null,
          live: streaming && !text && !steps.length,
        },
      });
    for (const step of steps)
      marks.push({ at: at(step.offset ?? 0), item: { kind: "step", step } });
  }

  const blocks: Block[] = [];
  let from = 0;
  let items: WorkItem[] = [];
  const work = (live = false) => {
    if (items.length || live)
      blocks.push({ kind: "work", key: `work-${blocks.length}`, items, live });
    items = [];
  };
  const write = (piece: string) =>
    blocks.push({ kind: "text", key: `text-${blocks.length}`, text: piece });
  for (const mark of marks) {
    const cut = breakAt(text, mark.at);
    if (cut > from && text.slice(from, cut).trim()) {
      work();
      write(text.slice(from, cut).replace(/^\n+|\s+$/g, ""));
      from = cut;
    }
    items.push(mark.item);
  }
  const rest = text.slice(from);
  work(streaming && !rest.trim());
  if (rest.trim()) write(rest.replace(/^\n+/, ""));
  return blocks;
}

/** "12s", "1m 5s". */
export function took(ms: number) {
  const seconds = Math.max(1, Math.round(ms / 1000));
  return seconds < 60
    ? `${seconds}s`
    : `${Math.floor(seconds / 60)}m ${seconds % 60}s`;
}

export function host(value: string) {
  try {
    return new URL(value).hostname.replace(/^www\./, "");
  } catch {
    return value;
  }
}

/** A search that wasn't sent: it had words from a recording (server: agent/kept.py). */
const KEPT = "Kept words from a recording here";

/** One line per tool call, in the words the person would use. */
export function stepCopy(step: AgentStep) {
  const result = step.result ? ` · ${step.result}` : "";
  if (step.result === KEPT)
    return step.kind === "weather"
      ? `Didn't check the weather in ${step.detail}: that's from a recording`
      : `Didn't search “${step.detail}”: it has words from a recording`;
  switch (step.kind) {
    case "search":
      if (step.status === "running") return `Searching “${step.detail}”…`;
      if (step.status === "skipped")
        return `Skipped searching “${step.detail}”`;
      if (step.status === "failed")
        return `Search didn't work: “${step.detail}”${result}`;
      return `Searched “${step.detail}”${result}`;
    case "read": {
      const site = host(step.detail);
      if (step.status === "running") return `Reading ${site}…`;
      if (step.status === "skipped") return `Skipped ${site}`;
      if (step.status === "failed")
        return `Couldn't read ${site}${
          step.result && step.result !== "Couldn't read the page"
            ? ` · ${step.result.charAt(0).toLowerCase()}${step.result.slice(1)}`
            : ""
        }`;
      return `Read ${site}`;
    }
    case "calculate":
      if (step.tool === "query_table") {
        if (step.status === "running")
          return `Working it out from ${step.detail}…`;
        if (step.status !== "done")
          return `A question to ${step.detail} didn't work`;
        return `Worked it out from ${step.detail}${result}`;
      }
      if (step.status === "running") return `Calculating ${step.detail}…`;
      if (step.status === "failed")
        return `Couldn't calculate ${step.detail}${result}`;
      return `Calculated ${step.detail} ${step.result}`.trim();
    case "time":
      return step.status === "running"
        ? "Checking the date and time…"
        : "Checked the date and time";
    case "transcript":
      return transcriptCopy(step, result);
    case "library": {
      const about = step.detail ? ` for “${step.detail}”` : "";
      if (step.status === "running") return `Searching your Library${about}…`;
      if (step.status === "skipped")
        return `Skipped searching your Library${about}`;
      if (step.status === "failed")
        return `Couldn't search your Library${about}${result}`;
      return `Searched your Library${about}${result}`;
    }
    case "project":
      return projectCopy(step, result);
    case "edit":
      return editCopy(step, result);
    case "form":
      if (step.tool === "fill_form") {
        if (step.status === "running")
          return `Drafting values for ${step.detail}…`;
        if (step.status !== "done")
          return `Couldn't draft values for ${step.detail}${result}`;
        return `Drafted values for ${step.detail} for your review`;
      }
      if (step.status === "running")
        return `Reading the fields of ${step.detail}…`;
      if (step.status !== "done")
        return `Couldn't read the fields of ${step.detail}${result}`;
      return `Read the fields of ${step.detail}${result}`;
    case "page":
      if (step.tool === "open_page") {
        if (step.status === "running")
          return "Opening the page in Aether's browser…";
        if (step.status !== "done") return `Couldn't open the page${result}`;
        return `Opened ${step.detail} in Aether's browser`;
      }
      if (step.tool === "look_at_page") {
        if (step.status === "running") return "Looking at the page…";
        if (step.status !== "done") return `Couldn't see the page${result}`;
        return `Looked at ${step.detail}`;
      }
      if (step.tool === "scroll_page") {
        if (step.status === "running") return "Scrolling the page…";
        if (step.status !== "done") return `Couldn't scroll the page${result}`;
        return `Scrolled through ${step.detail}`;
      }
      if (step.tool === "fill_page") {
        if (step.status === "running") return "Drafting values for the page…";
        if (step.status !== "done")
          return `Couldn't draft values for the page${result}`;
        return `Drafted values for ${step.detail} for your review`;
      }
      if (step.status === "running") return "Reading the page's fields…";
      if (step.status !== "done") return `Couldn't read the page${result}`;
      return `Read the fields of ${step.detail}${result}`;
    case "weather":
      if (step.status === "running")
        return `Checking the weather in ${step.detail}…`;
      if (step.status !== "done")
        return `Couldn't get the weather for ${step.detail}${result}`;
      return `Checked the weather in ${step.detail}${result}`;
    case "news":
      if (step.status === "running")
        return `Reading the news on ${step.detail}…`;
      if (step.status !== "done")
        return `Couldn't look up the news on ${step.detail}${result}`;
      return `Read the news on ${step.detail}${result}`;
    case "memory":
      if (step.status === "running") return "Suggesting a memory…";
      if (step.status !== "done")
        return `Couldn't suggest “${step.detail}”${result}`;
      if (step.result === "Already saved")
        return `Already remembered “${step.detail}”`;
      return `Suggested remembering “${step.detail}”`;
    case "invalid":
      return `Invalid tool call${step.result ? ` (${step.result})` : ""}`;
    default:
      return step.label;
  }
}

function transcriptCopy(step: AgentStep, result: string) {
  const failed = step.status === "failed" || step.status === "skipped";
  if (step.tool === "read_closely") {
    // Before notes are written: who said what, and who took on which action.
    const what = `the ${step.detail || "recording"}`;
    if (step.status === "running") return `Reading ${what}…`;
    if (step.status === "failed") return `Couldn't read ${what} closely`;
    if (step.status === "skipped") return "Cut the close reading short";
    return `Read ${what} closely`;
  }
  if (step.tool === "read_transcript") {
    if (step.status === "running") return "Reading a transcript…";
    if (failed) return `Couldn't read that recording${result}`;
    return `Read the transcript of “${step.detail}”${
      step.result.includes(" · part ")
        ? ` · ${step.result.split(" · ")[1]}`
        : ""
    }`;
  }
  if (step.tool === "search_transcripts") {
    if (step.status === "running")
      return `Searching your recordings for “${step.detail}”…`;
    if (failed)
      return `Couldn't search your recordings for “${step.detail}”${result}`;
    return `Searched your recordings for “${step.detail}”${result}`;
  }
  const matching = step.detail ? ` matching “${step.detail}”` : "";
  if (step.status === "running") return "Looking through your recordings…";
  if (failed) return `Couldn't list your recordings${result}`;
  return `Listed your recordings${matching}${result}`;
}

/** Looking things up in the chat's project: its long files, and its other chats. */
function projectCopy(step: AgentStep, result: string) {
  const failed = step.status === "failed" || step.status === "skipped";
  if (step.tool === "read_file") {
    if (step.status === "running") return `Reading ${step.detail}…`;
    if (failed) return `Couldn't read ${step.detail}${result}`;
    // "plan.pdf, part 2 of 5": which part, when it isn't all of it.
    const part = step.result.match(/, (part \d+ of \d+)$/)?.[1];
    return `Read ${step.detail}${part ? ` · ${part}` : ""}`;
  }
  const where = step.tool === "search_chats" ? "chats" : "files";
  if (step.status === "running")
    return `Searching the project's ${where} for “${step.detail}”…`;
  if (failed)
    return `Couldn't search the project's ${where} for “${step.detail}”${result}`;
  return `Searched the project's ${where} for “${step.detail}”${result}`;
}

/** Opening a file with its lines numbered, and drafting changes to it. */
function editCopy(step: AgentStep, result: string) {
  const part = step.result.match(/^Part \d+ of \d+$/)
    ? ` · ${step.result.toLowerCase()}`
    : "";
  const looked = step.tool === "look_at_file" || step.result === LOOKED_FIRST;
  if (looked) {
    if (step.status === "running") return `Looking at ${step.detail}…`;
    if (step.status !== "done" && step.result !== LOOKED_FIRST)
      return `Couldn't open ${step.detail}${result}`;
    return `Looked at ${step.detail}`;
  }
  if (step.tool === "edit_picture" || step.tool === "edit_pdf") {
    if (step.status === "running") return `Editing ${step.detail}…`;
    if (step.status !== "done") return `Couldn't edit ${step.detail}${result}`;
    return `Edited ${step.detail}`;
  }
  const opened = step.tool === "open_file" || step.result === OPENED_FIRST;
  if (opened) {
    if (step.status === "running") return `Opening ${step.detail}…`;
    if (step.status !== "done" && step.result !== OPENED_FIRST)
      return `Couldn't open ${step.detail}${result}`;
    return `Opened ${step.detail}${part}`;
  }
  if (step.status === "running") return `Drafting changes to ${step.detail}…`;
  if (step.status !== "done") return `Couldn't change ${step.detail}${result}`;
  // "3 changes to review": the card under the answer has them.
  const count = step.result.match(/^\d+ changes?/)?.[0];
  return `Drafted ${count ?? "changes"} to ${step.detail}`;
}
/** Asked to change a file it hadn't seen with its numbers, it gets those first. */
const OPENED_FIRST = "Opened it first";
/** And where things are in a picture, once steps before have moved them. */
const LOOKED_FIRST = "Looked first";

const ENDINGS = new Set(["limit", "note"]);

/** What a spreadsheet was asked, its parts below each other as they're usually written. */
export const sqlLines = (sql: string) =>
  sql.includes("\n")
    ? sql
    : sql.replace(
        /('(?:[^']|'')*'|"[^"]*"|\([^()]*\))|\s+(?=(?:from|(?:left |right |inner |full |cross )?join|where|group by|having|order by|limit|union(?: all)?)\b)/gi,
        (_, kept?: string) => kept ?? "\n",
      );

/** A finished stretch in a few words: "Searched the web 2×, read 2 pages". */
export function workSummary(items: WorkItem[]) {
  const steps = items.flatMap((item) =>
    item.kind === "step" && !ENDINGS.has(item.step.kind) ? [item.step] : [],
  );
  if (!steps.length) {
    const thoughts = items.filter((item) => item.kind === "thought");
    const known = thoughts.filter((thought) => thought.ms != null);
    if (known.length)
      return `Thought for ${took(known.reduce((sum, thought) => sum + thought.ms!, 0))}`;
    if (thoughts.length) return "Thought process";
    const last = items.at(-1);
    return last?.kind === "step" ? last.step.label : "";
  }
  if (steps.length === 1) {
    const [step] = steps as [AgentStep];
    if (step.tool === "read_closely" && step.status === "done" && step.ms)
      return `${stepCopy(step)} for ${took(step.ms)}`;
    if (step.status === "done" && ["search", "library"].includes(step.kind))
      return step.kind === "search"
        ? "Searched the web"
        : "Searched your Library";
    if (step.status === "done" && step.kind === "project")
      return step.tool === "search_chats"
        ? "Looked in the project's chats"
        : step.tool === "read_file"
          ? stepCopy({ ...step, result: "" })
          : "Searched the project's files";
    return step.kind === "calculate" && step.tool !== "query_table"
      ? stepCopy(step)
      : stepCopy({
          ...step,
          result:
            step.kind === "memory" || step.result === KEPT ? step.result : "",
        });
  }
  const done = steps.filter((step) => step.status === "done");
  const count = (test: (step: AgentStep) => boolean) =>
    done.filter(test).length;
  const kind = (name: AgentStep["kind"]) => count((step) => step.kind === name);
  const tool = (name: string) => count((step) => step.tool === name);
  const times = (n: number) => (n > 1 ? ` ${n}×` : "");
  const parts: string[] = [];
  const add = (n: number, words: string) => {
    if (n) parts.push(words);
  };
  const reads = kind("read");
  const transcripts = tool("read_transcript");
  const sums = kind("calculate") - tool("query_table");
  const others = sums + kind("time");
  const topics = kind("news");
  add(topics, `read the news on ${topics} topic${topics === 1 ? "" : "s"}`);
  add(kind("search"), `searched the web${times(kind("search"))}`);
  add(reads, `read ${reads} page${reads === 1 ? "" : "s"}`);
  add(kind("library"), `searched your Library${times(kind("library"))}`);
  const files = tool("search_files") + tool("read_file");
  const chats = tool("search_chats");
  if (files && chats) parts.push("looked through the project");
  else {
    add(files, "looked in the project's files");
    add(chats, "looked in the project's chats");
  }
  if (transcripts)
    parts.push(`read ${transcripts} transcript${transcripts === 1 ? "" : "s"}`);
  else add(kind("transcript"), "looked through your recordings");
  add(kind("weather"), "checked the weather");
  const named = (steps: AgentStep[], words: string) => {
    const names = [...new Set(steps.map((step) => step.detail))];
    add(
      names.length,
      `${words} ${names.length === 1 ? names[0] : `${names.length} files`}`,
    );
  };
  named(
    done.filter((step) => step.tool === "query_table"),
    "worked it out from",
  );
  const edits = done.filter(
    (step) => step.kind === "edit" && !LOOKS.has(step.tool),
  );
  const made = (step: AgentStep) =>
    step.tool === "edit_picture" || step.tool === "edit_pdf";
  named(edits.filter(made), "edited");
  named(
    edits.filter((step) => !made(step)),
    "drafted changes to",
  );
  const opened = tool("open_file") + tool("look_at_file");
  if (!edits.length)
    add(opened, opened === 1 ? "opened a file" : "opened files");
  if (tool("fill_form")) parts.push("drafted form values");
  else add(tool("form_fields"), "read a form");
  if (tool("fill_page")) parts.push("drafted values for the page");
  else if (tool("page_fields")) parts.push("read the page’s fields");
  else if (tool("look_at_page") + tool("scroll_page"))
    parts.push("looked at the page");
  else add(tool("open_page"), "opened a page");
  add(
    kind("memory"),
    kind("memory") === 1
      ? "suggested a memory"
      : `suggested ${kind("memory")} memories`,
  );
  if (others && !parts.length)
    parts.push(
      others === sums
        ? "calculated"
        : sums
          ? `used ${others} tools`
          : "checked the time",
    );
  if (!parts.length) return "Tried, without luck";
  // What fits on a phone's line; the rest is in the details.
  let line = parts[0]!;
  for (const part of parts.slice(1)) {
    if (`${line}, ${part}`.length > 42) break;
    line += `, ${part}`;
  }
  return line.charAt(0).toUpperCase() + line.slice(1);
}

/** What it's doing this moment, from the step that's running. */
export function workNow(items: WorkItem[]) {
  for (let n = items.length - 1; n >= 0; n--) {
    const item = items[n]!;
    if (item.kind === "step" && item.step.status === "running")
      return stepCopy(item.step).replace(/…$/, "");
  }
  return undefined;
}
