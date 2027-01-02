import { describe, expect, it } from "vitest";
import type { AgentStep, Message } from "./api";
import { suggestions } from "@/components/chat/MemoryApproval";
import { activityLine } from "@/components/settings/ActivityPane";
import { workingPhase } from "./status-words";
import {
  answerBlocks,
  host,
  sqlLines,
  stepCopy,
  took,
  workNow,
  workSummary,
  type WorkItem,
} from "./work";

const step = (patch: Partial<AgentStep>): AgentStep => ({
  tool: "web_search",
  kind: "search",
  label: "Searched the web",
  detail: "synthetic finals",
  status: "done",
  result: "",
  offset: 0,
  ...patch,
});

const message = (
  steps: AgentStep[],
  patch: Partial<Message> = {},
): Message => ({
  id: "a",
  chat_id: "c",
  role: "assistant",
  status: "complete",
  content: "",
  created_at: "2026-12-04",
  agent: {
    tools: [],
    steps,
    model_calls: 2,
    searches: 1,
    reads: 1,
    calculations: 0,
    library_searches: 0,
    project_calls: 0,
    recordings: false,
    transcript_calls: 0,
    invalid_calls: 0,
    answered_early: false,
    loop_ms: 4200,
  },
  ...patch,
});

/** The line a finished stretch with these steps shows. */
const summary = (...steps: AgentStep[]) =>
  workSummary(steps.map((step): WorkItem => ({ kind: "step", step })));

describe("a close reading before notes", () => {
  const reading = (patch: Partial<AgentStep> = {}) =>
    step({
      tool: "read_closely",
      kind: "transcript",
      detail: "recording",
      ms: 136_000,
      ...patch,
    });

  it("says what it's doing, and for how long it did", () => {
    expect(stepCopy(reading({ status: "running" }))).toBe(
      "Reading the recording…",
    );
    expect(summary(reading())).toBe("Read the recording closely for 2m 16s");
    expect(summary(reading({ detail: "transcript", ms: null }))).toBe(
      "Read the transcript closely",
    );
    expect(summary(reading({ status: "skipped" }))).toBe(
      "Cut the close reading short",
    );
  });

  it("keeps what it thought and what it put down apart", () => {
    const reasoning = "Avery runs it.\n\n## People\n- Avery: runs it";
    const [work, text] = answerBlocks(
      message([reading()], {
        content: "# Booking sync",
        reasoning,
        agent: {
          ...message([reading()]).agent!,
          thoughts: [
            { start: 0, offset: 0, step: 1, ms: 107_000, findings: false },
            { start: 16, offset: 0, step: 1, ms: 29_000, findings: true },
          ],
        },
      }),
    );
    expect(work).toMatchObject({
      items: [
        { kind: "step" },
        { kind: "thought", text: "Avery runs it." },
        {
          kind: "thought",
          text: "## People\n- Avery: runs it",
          findings: true,
        },
      ],
    });
    expect(text).toMatchObject({ kind: "text", text: "# Booking sync" });
  });
});

describe("changes to files", () => {
  const edit = (patch: Partial<AgentStep> = {}) =>
    step({
      tool: "edit_file",
      kind: "edit",
      label: "Drafted changes",
      detail: "Room rental.docx",
      result: "3 changes to review",
      ...patch,
    });
  const open = (patch: Partial<AgentStep> = {}) =>
    edit({ tool: "open_file", label: "Opened a file", result: "", ...patch });

  it("says what was opened and drafted", () => {
    expect(stepCopy(open())).toBe("Opened Room rental.docx");
    expect(stepCopy(open({ result: "Part 2 of 5" }))).toBe(
      "Opened Room rental.docx · part 2 of 5",
    );
    expect(stepCopy(open({ status: "running" }))).toBe(
      "Opening Room rental.docx…",
    );
    expect(stepCopy(edit())).toBe("Drafted 3 changes to Room rental.docx");
    expect(stepCopy(edit({ result: "1 change to review" }))).toBe(
      "Drafted 1 change to Room rental.docx",
    );
    expect(stepCopy(edit({ status: "running", result: "" }))).toBe(
      "Drafting changes to Room rental.docx…",
    );
    // It gets the file with its numbers first: that's no mistake.
    expect(
      stepCopy(edit({ status: "failed", result: "Opened it first" })),
    ).toBe("Opened Room rental.docx");
    expect(
      stepCopy(edit({ status: "failed", result: "Nothing to change" })),
    ).toBe("Couldn't change Room rental.docx · Nothing to change");
  });

  it("sums them up by the file", () => {
    expect(summary(open(), edit())).toBe("Drafted changes to Room rental.docx");
    expect(summary(open(), edit(), edit({ detail: "Budget.xlsx" }))).toBe(
      "Drafted changes to 2 files",
    );
    expect(summary(open(), open({ detail: "Budget.xlsx" }))).toBe(
      "Opened files",
    );
  });

  it("says what was done to pictures and PDFs, which are there to see", () => {
    const photo = { detail: "garden.jpg", result: "" };
    const crop = (patch: Partial<AgentStep> = {}) =>
      edit({ tool: "edit_picture", ...photo, ...patch });
    const pages = edit({ tool: "edit_pdf", detail: "Lease.pdf", result: "" });
    const look = edit({ tool: "look_at_file", detail: "Lease.pdf" });
    expect(stepCopy(crop())).toBe("Edited garden.jpg");
    expect(stepCopy(crop({ status: "running" }))).toBe("Editing garden.jpg…");
    expect(
      stepCopy(crop({ status: "failed", result: "Nothing to change" })),
    ).toBe("Couldn't edit garden.jpg · Nothing to change");
    // Where things are now is only known once it has seen it again: that's no mistake.
    expect(stepCopy(crop({ status: "failed", result: "Looked first" }))).toBe(
      "Looked at garden.jpg",
    );
    expect(stepCopy({ ...look, result: "" })).toBe("Looked at Lease.pdf");
    expect(stepCopy({ ...look, status: "running" })).toBe(
      "Looking at Lease.pdf…",
    );
    expect(summary(look)).toBe("Looked at Lease.pdf");
    // Corrected once, it's still one picture.
    expect(summary(crop(), crop())).toBe("Edited garden.jpg");
    expect(summary(look, pages, crop())).toBe("Edited 2 files");
    expect(summary(open(), crop(), step({ kind: "read" }))).toBe(
      "Read 1 page, edited garden.jpg",
    );
  });
});

describe("a project's steps", () => {
  const files = step({
    tool: "search_files",
    kind: "project",
    detail: "turning the heap",
    result: "2 files",
  });
  const read = step({
    tool: "read_file",
    kind: "project",
    detail: "Handbook.pdf",
    result: "Handbook.pdf, part 2 of 5",
  });
  const chats = step({
    tool: "search_chats",
    kind: "project",
    detail: "timer",
    result: "Watering plan",
  });

  it("say what was looked for, and where", () => {
    expect(stepCopy(files)).toBe(
      "Searched the project's files for “turning the heap” · 2 files",
    );
    expect(stepCopy({ ...files, status: "running", result: "" })).toBe(
      "Searching the project's files for “turning the heap”…",
    );
    expect(stepCopy(read)).toBe("Read Handbook.pdf · part 2 of 5");
    expect(stepCopy({ ...read, result: "Handbook.pdf" })).toBe(
      "Read Handbook.pdf",
    );
    expect(
      stepCopy({ ...read, status: "failed", result: "No such file" }),
    ).toBe("Couldn't read Handbook.pdf · No such file");
    expect(stepCopy(chats)).toBe(
      "Searched the project's chats for “timer” · Watering plan",
    );
  });

  it("make one line together", () => {
    expect(summary(files)).toBe("Searched the project's files");
    expect(summary(read)).toBe("Read Handbook.pdf");
    expect(summary(files, read)).toBe("Looked in the project's files");
    expect(summary(chats)).toBe("Looked in the project's chats");
    expect(summary(files, chats)).toBe("Looked through the project");
  });
});

describe("agent step copy", () => {
  it("describes each tool in plain words", () => {
    expect(stepCopy(step({ result: "8 results" }))).toBe(
      "Searched “synthetic finals” · 8 results",
    );
    expect(stepCopy(step({ status: "running" }))).toBe(
      "Searching “synthetic finals”…",
    );
    const read = step({
      kind: "read",
      tool: "read_page",
      detail: "https://www.example.org/finals",
    });
    expect(stepCopy(read)).toBe("Read example.org");
    expect(
      stepCopy({ ...read, status: "failed", result: "Couldn't read the page" }),
    ).toBe("Couldn't read example.org");
    expect(
      stepCopy({
        ...read,
        status: "failed",
        result: "Blocks automated readers",
      }),
    ).toBe("Couldn't read example.org · blocks automated readers");
    expect(stepCopy({ ...read, status: "skipped" })).toBe(
      "Skipped example.org",
    );
    expect(
      stepCopy(step({ kind: "calculate", detail: "6*7", result: "= 42" })),
    ).toBe("Calculated 6*7 = 42");
    expect(stepCopy(step({ kind: "time" }))).toBe("Checked the date and time");
    expect(
      stepCopy(
        step({ kind: "invalid", status: "failed", result: "Unknown tool" }),
      ),
    ).toBe("Invalid tool call (Unknown tool)");
    expect(
      stepCopy(step({ kind: "limit", label: "Reached the step limit" })),
    ).toBe("Reached the step limit");
  });

  it("summarizes a finished run and labels a live one", () => {
    const steps = [
      step({}),
      step({
        kind: "read",
        tool: "read_page",
        detail: "https://example.org/a",
      }),
      step({
        kind: "read",
        tool: "read_page",
        detail: "https://example.net/b",
      }),
    ];
    expect(summary(...steps)).toBe("Searched the web, read 2 pages");
    expect(summary(step({ detail: "finals", result: "8 results" }))).toBe(
      "Searched the web",
    );
    expect(
      summary(step({ kind: "calculate", detail: "6*7", result: "= 42" })),
    ).toBe("Calculated 6*7 = 42");
    expect(summary(step({ status: "failed", result: "Budget used up" }))).toBe(
      "Search didn't work: “synthetic finals”",
    );
    const kept = {
      status: "failed" as const,
      result: "Kept words from a recording here",
    };
    const why =
      "Didn't search “synthetic finals”: it has words from a recording";
    expect(stepCopy(step(kept))).toBe(why);
    expect(summary(step(kept))).toBe(why);
    expect(
      stepCopy(step({ ...kept, kind: "weather", detail: "Friday Harbor" })),
    ).toBe(
      "Didn't check the weather in Friday Harbor: that's from a recording",
    );
    expect(
      workNow([
        { kind: "step", step: step({}) },
        {
          kind: "step",
          step: step({
            kind: "read",
            status: "running",
            detail: "https://example.org",
          }),
        },
      ]),
    ).toBe("Reading example.org");
    expect(workNow([{ kind: "step", step: step({}) }])).toBeUndefined();
    expect(host("not a url")).toBe("not a url");
  });

  it("names the running tool in the working line", () => {
    const live = message([step({ kind: "read", status: "running" })], {
      status: "streaming",
    });
    expect(workingPhase(live, "search")?.label).toBe("Reading a page");
    const calc = message([step({ kind: "calculate", status: "running" })], {
      status: "streaming",
    });
    expect(workingPhase(calc, "search")).toMatchObject({
      kind: "search",
      label: "Calculating",
    });
  });

  it("writes one Activity line per tool call", () => {
    const item = {
      id: "1",
      created_at: "2026-12-04T12:00:00+00:00",
      tool: "read_page",
      tier: "read" as const,
      summary: "https://www.example.org/finals",
      status: "done" as const,
    };
    expect(activityLine(item)).toBe("Read example.org");
    expect(
      activityLine({ ...item, tool: "web_search", summary: "finals" }),
    ).toBe("Searched “finals”");
    expect(
      activityLine({ ...item, tool: "invalid", summary: "delete_files" }),
    ).toBe("Invalid tool call: delete_files");
  });

  it("says what happened in Aether's browser", () => {
    const item = {
      id: "2",
      created_at: "2026-12-10T12:00:00+00:00",
      tool: "tap",
      tier: "act" as const,
      summary: "Submit",
      status: "done" as const,
      client: "Aether's browser",
    };
    expect(activityLine(item)).toBe("You pressed “Submit”");
    expect(activityLine({ ...item, tool: "press", status: "refused" })).toBe(
      "Didn't press “Submit”",
    );
    expect(
      activityLine({
        ...item,
        tool: "type_into_page",
        summary: "Garden sign-up",
      }),
    ).toBe("Typed your values into Garden sign-up");
    expect(
      activityLine({ ...item, tool: "open_page", summary: "httpbin.org" }),
    ).toBe("Opened httpbin.org in Aether's browser");
    expect(
      activityLine({ ...item, tool: "page_fields", summary: "Garden sign-up" }),
    ).toBe("Read the fields of Garden sign-up");
    expect(
      activityLine({ ...item, tool: "fill_page", summary: "Garden sign-up" }),
    ).toBe("Drafted values for Garden sign-up");
    expect(
      activityLine({
        ...item,
        tool: "look_at_page",
        summary: "Garden sign-up",
      }),
    ).toBe("Looked at Garden sign-up");
    expect(
      activityLine({ ...item, tool: "scroll_page", summary: "Garden sign-up" }),
    ).toBe("Scrolled through Garden sign-up");
  });
});

describe("the Library tool", () => {
  const library = step({
    tool: "library_search",
    kind: "library",
    label: "Searched your Library",
    detail: "orchard ledger",
    result: "2 files",
  });

  it("says where it looked", () => {
    expect(stepCopy(library)).toBe(
      "Searched your Library for “orchard ledger” · 2 files",
    );
    expect(stepCopy({ ...library, status: "running", result: "" })).toBe(
      "Searching your Library for “orchard ledger”…",
    );
    expect(
      stepCopy({ ...library, status: "failed", result: "Budget used up" }),
    ).toBe(
      "Couldn't search your Library for “orchard ledger” · Budget used up",
    );
    expect(stepCopy({ ...library, status: "skipped" })).toBe(
      "Skipped searching your Library for “orchard ledger”",
    );
    expect(
      activityLine({
        id: "1",
        created_at: "2026-12-05T12:00:00+00:00",
        tool: "library_search",
        tier: "read",
        summary: "orchard ledger",
        status: "done",
      }),
    ).toBe("Searched your Library for “orchard ledger”");
  });

  it("joins the summary and the working line", () => {
    expect(summary(library)).toBe("Searched your Library");
    // As much as fits on a phone's line; the rest is in the details.
    expect(
      summary(
        step({}),
        step({ kind: "read", detail: "https://example.org/a" }),
        library,
        library,
      ),
    ).toBe("Searched the web, read 1 page");
    expect(summary(library, library)).toBe("Searched your Library 2×");
    const live = message([{ ...library, status: "running" }], {
      status: "streaming",
    });
    expect(workingPhase(live, "search")).toMatchObject({
      kind: "search",
      label: "Searching your Library",
    });
  });
});

describe("the transcript tools", () => {
  const read = step({
    tool: "read_transcript",
    kind: "transcript",
    label: "Read a transcript",
    detail: "Team sync",
    result: "Team sync · part 1 of 3",
  });

  it("names the recording, not its id", () => {
    expect(stepCopy(read)).toBe(
      "Read the transcript of “Team sync” · part 1 of 3",
    );
    expect(stepCopy({ ...read, result: "Team sync" })).toBe(
      "Read the transcript of “Team sync”",
    );
    expect(stepCopy({ ...read, status: "running" })).toBe(
      "Reading a transcript…",
    );
    expect(
      stepCopy({ ...read, status: "failed", result: "Not found or not ready" }),
    ).toBe("Couldn't read that recording · Not found or not ready");
    const search = {
      ...read,
      tool: "search_transcripts",
      detail: "storage",
      result: "2 matches",
    };
    expect(stepCopy(search)).toBe(
      "Searched your recordings for “storage” · 2 matches",
    );
    const list = {
      ...read,
      tool: "list_recordings",
      detail: "",
      result: "5 recordings",
    };
    expect(stepCopy(list)).toBe("Listed your recordings · 5 recordings");
    expect(stepCopy({ ...list, detail: "sync" })).toBe(
      "Listed your recordings matching “sync” · 5 recordings",
    );
    expect(summary(list, read)).toBe("Read 1 transcript");
    expect(summary(list, list)).toBe("Looked through your recordings");
  });
});

describe("the memory tool", () => {
  const suggested = step({
    tool: "remember",
    kind: "memory",
    label: "Suggested a memory",
    detail: "Prefers metric units",
    result: "Waiting for you",
  });

  it("says what it suggested, and counts it in the summary", () => {
    expect(stepCopy(suggested)).toBe(
      "Suggested remembering “Prefers metric units”",
    );
    expect(stepCopy({ ...suggested, result: "Already saved" })).toBe(
      "Already remembered “Prefers metric units”",
    );
    expect(stepCopy({ ...suggested, status: "running", result: "" })).toBe(
      "Suggesting a memory…",
    );
    expect(
      stepCopy({ ...suggested, status: "failed", result: "Invalid arguments" }),
    ).toBe("Couldn't suggest “Prefers metric units” · Invalid arguments");
    expect(summary(suggested)).toBe(
      "Suggested remembering “Prefers metric units”",
    );
    expect(summary(step({}), suggested, suggested)).toBe(
      "Searched the web, suggested 2 memories",
    );
    expect(
      suggestions([suggested, { ...suggested, result: "Already saved" }]),
    ).toHaveLength(1);
    const item = {
      id: "1",
      created_at: "2026-12-06T07:00:00+00:00",
      tool: "remember",
      tier: "write" as const,
      summary: "Prefers metric units",
      status: "done" as const,
    };
    expect(activityLine(item)).toBe(
      "Suggested remembering “Prefers metric units”",
    );
    expect(activityLine({ ...item, status: "failed" })).toBe(
      "Couldn't suggest “Prefers metric units”",
    );
  });
});

describe("the weather tool", () => {
  const checked = step({
    tool: "weather",
    kind: "weather",
    label: "Checked the weather",
    detail: "Synthetic City",
    result: "64 °F · Apple Weather + Open-Meteo",
  });

  it("names the place and the services, and counts it in the summary", () => {
    expect(stepCopy(checked)).toBe(
      "Checked the weather in Synthetic City · 64 °F · Apple Weather + Open-Meteo",
    );
    expect(stepCopy({ ...checked, status: "running", result: "" })).toBe(
      "Checking the weather in Synthetic City…",
    );
    expect(
      stepCopy({ ...checked, status: "failed", result: "Place not found" }),
    ).toBe("Couldn't get the weather for Synthetic City · Place not found");
    expect(summary(checked)).toBe("Checked the weather in Synthetic City");
    expect(summary(step({}), checked)).toBe(
      "Searched the web, checked the weather",
    );
    const live = message([{ ...checked, status: "running" }], {
      status: "streaming",
    });
    expect(workingPhase(live, "search")).toMatchObject({
      kind: "search",
      label: "Checking the weather",
    });
    const item = {
      id: "1",
      created_at: "2026-12-06T12:00:00+00:00",
      tool: "weather",
      tier: "read" as const,
      summary: "Synthetic City",
      status: "done" as const,
    };
    expect(activityLine(item)).toBe("Checked the weather in Synthetic City");
    expect(activityLine({ ...item, status: "failed" })).toBe(
      "Couldn't get the weather for Synthetic City",
    );
  });
});

describe("an answer in the order it came about", () => {
  const shape = (message: Message) =>
    answerBlocks(message).map((block) =>
      block.kind === "text"
        ? block.text
        : `${block.live ? "live " : ""}[${block.items
            .map((item) =>
              item.kind === "thought"
                ? `thought: ${item.text}`
                : item.step.tool,
            )
            .join(", ")}]`,
    );
  const text = "First part.\n\nSecond part.\n\nThe end.";
  const thought = (start: number, offset: number, step: number, ms = 1000) => ({
    start,
    offset,
    step,
    ms,
    findings: false,
  });

  it("puts each stretch of work between its paragraphs", () => {
    const steps = [
      step({ tool: "web_search", offset: 0 }),
      step({ tool: "read_page", kind: "read", offset: 13 }),
    ];
    const done = message(steps, {
      content: text,
      reasoning: "Look it up.Now read.Write it.",
    });
    done.agent!.thoughts = [
      thought(0, 0, 0),
      thought(11, 13, 1),
      thought(20, 27, 2),
    ];
    expect(shape(done)).toEqual([
      "[thought: Look it up., web_search]",
      "First part.",
      "[thought: Now read., read_page]",
      "Second part.",
      "[thought: Write it.]",
      "The end.",
    ]);
  });

  it("keeps a paragraph whole when a step's place is a little off", () => {
    expect(shape(message([step({ offset: 9 })], { content: text }))).toEqual([
      "First part.",
      "[web_search]",
      "Second part.\n\nThe end.",
    ]);
  });

  it("counts an emoji as the server does", () => {
    expect(
      shape(
        message([step({ offset: 5 })], { content: "🌱 ok\n\nThen the rest." }),
      ),
    ).toEqual(["🌱 ok", "[web_search]", "Then the rest."]);
  });

  it("is live until there are words after it", () => {
    const live = (patch: Partial<Message>, steps: AgentStep[] = []) =>
      shape(message(steps, { status: "streaming", ...patch }));
    expect(live({})).toEqual(["live []"]);
    expect(live({}, [step({ status: "running" })])).toEqual([
      "live [web_search]",
    ]);
    expect(live({ content: "Words" }, [step({})])).toEqual([
      "[web_search]",
      "Words",
    ]);
    expect(live({ content: "Words" }, [step({}), step({ offset: 5 })])).toEqual(
      ["[web_search]", "Words", "live [web_search]"],
    );
  });

  it("shows a search before the answer the same way", () => {
    const { agent: _, ...plain } = message([]);
    expect(
      shape({
        ...plain,
        content: "Found it.",
        reasoning: "Hm.",
        web: { status: "used", queries: ["finals"], source_count: 1 },
      } as Message),
    ).toEqual(["[web_search, thought: Hm.]", "Found it."]);
  });

  it("writes times short", () => {
    expect(took(200)).toBe("1s");
    expect(took(12_400)).toBe("12s");
    expect(took(65_000)).toBe("1m 5s");
  });
});

describe("the daily brief's steps", () => {
  const news = (detail: string, more = {}) =>
    step({
      tool: "news",
      kind: "news",
      label: "Read the news",
      detail,
      result: "3 stories",
      ...more,
    });

  it("say which topic, and count the topics in the summary", () => {
    expect(stepCopy(news("Small AI models"))).toBe(
      "Read the news on Small AI models · 3 stories",
    );
    expect(
      stepCopy(news("Small AI models", { status: "running", result: "" })),
    ).toBe("Reading the news on Small AI models…");
    expect(
      stepCopy(
        news("Rooftop gardens", {
          status: "failed",
          result: "Search didn't answer",
        }),
      ),
    ).toBe(
      "Couldn't look up the news on Rooftop gardens · Search didn't answer",
    );
    expect(
      summary(
        step({ tool: "weather", kind: "weather", detail: "Denver" }),
        news("Small AI models"),
        news("Data rules for banks"),
      ),
    ).toBe("Read the news on 2 topics");
    expect(summary(news("Small AI models"))).toBe(
      "Read the news on Small AI models",
    );
    expect(
      activityLine({
        id: "1",
        created_at: "2026-12-22T14:00:00+00:00",
        tool: "news",
        tier: "read",
        summary: "Small AI models",
        status: "done",
      }),
    ).toBe("Read the news on Small AI models");
  });
});

describe("questions to a spreadsheet", () => {
  const ask = (patch: Partial<AgentStep> = {}) =>
    step({
      tool: "query_table",
      kind: "calculate",
      detail: "Spending.xlsx",
      result: "= 1,119.02",
      code: "SELECT SUM(Amount) FROM Spending",
      ...patch,
    });
  it("say what they were worked out from", () => {
    expect(stepCopy(ask({ status: "running" }))).toBe(
      "Working it out from Spending.xlsx…",
    );
    expect(stepCopy(ask())).toBe(
      "Worked it out from Spending.xlsx · = 1,119.02",
    );
    expect(stepCopy(ask({ status: "failed" }))).toBe(
      "A question to Spending.xlsx didn't work",
    );
    expect(summary(ask())).toBe("Worked it out from Spending.xlsx");
    expect(summary(ask(), ask(), ask({ detail: "plan.csv" }))).toBe(
      "Worked it out from 2 files",
    );
  });

  it("are read line by line, whatever stands in quotes or brackets", () => {
    expect(
      sqlLines(
        "SELECT Category, SUM(Amount) FROM Spending WHERE Note = 'from where' AND Id IN (SELECT Id FROM b) GROUP BY Category ORDER BY 2 DESC LIMIT 5",
      ).split("\n"),
    ).toEqual([
      "SELECT Category, SUM(Amount)",
      "FROM Spending",
      "WHERE Note = 'from where' AND Id IN (SELECT Id FROM b)",
      "GROUP BY Category",
      "ORDER BY 2 DESC",
      "LIMIT 5",
    ]);
    expect(sqlLines("SELECT 1\n  FROM a")).toBe("SELECT 1\n  FROM a");
  });
});
