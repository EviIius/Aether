import { describe, expect, it } from "vitest";
import type { AgentStep, Message } from "./api";
import {
  agentSummary,
  host,
  liveLabel,
  stepCopy,
} from "@/components/chat/AgentActivity";
import { suggestions } from "@/components/chat/MemoryApproval";
import { activityLine } from "@/components/settings/ActivityPane";
import { workingPhase } from "./status-words";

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
    transcript_calls: 0,
    invalid_calls: 0,
    answered_early: false,
    loop_ms: 4200,
  },
  ...patch,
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
    expect(agentSummary(message(steps))).toBe(
      "Searched the web · read 2 pages · 4.2 s",
    );
    expect(agentSummary(message([step({ kind: "calculate" })]))).toBe(
      "Calculated · 4.2 s",
    );
    expect(
      liveLabel([
        step({}),
        step({
          kind: "read",
          status: "running",
          detail: "https://example.org",
        }),
      ]),
    ).toBe("Reading example.org…");
    expect(liveLabel([step({})])).toBe("Working…");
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
      kind: "working",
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
    expect(agentSummary(message([library]))).toBe(
      "Searched your Library · 4.2 s",
    );
    expect(
      agentSummary(
        message([
          step({}),
          step({ kind: "read", detail: "https://example.org/a" }),
          library,
          library,
        ]),
      ),
    ).toBe("Searched the web · read 1 page · searched your Library 2× · 4.2 s");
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
    expect(agentSummary(message([list, read]))).toBe(
      "Read 1 transcript · 4.2 s",
    );
    expect(agentSummary(message([list]))).toBe(
      "Looked through your recordings · 4.2 s",
    );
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
    expect(agentSummary(message([suggested]))).toBe(
      "Suggested a memory · 4.2 s",
    );
    expect(agentSummary(message([step({}), suggested, suggested]))).toBe(
      "Searched the web · suggested 2 memories · 4.2 s",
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
    expect(agentSummary(message([checked]))).toBe(
      "Checked the weather · 4.2 s",
    );
    expect(agentSummary(message([step({}), checked]))).toBe(
      "Searched the web · checked the weather · 4.2 s",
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
