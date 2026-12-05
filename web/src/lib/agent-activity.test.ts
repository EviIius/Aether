import { describe, expect, it } from "vitest";
import type { AgentStep, Message } from "./api";
import {
  agentSummary,
  host,
  liveLabel,
  stepCopy,
} from "@/components/chat/AgentActivity";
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
