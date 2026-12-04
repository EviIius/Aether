import { describe, expect, it } from "vitest";
import { activityLine } from "@/components/settings/ActivityPane";
import {
  LOCAL_ENDPOINT,
  tailnetEndpoint,
} from "@/components/settings/ConnectedAppsPane";

describe("connected apps", () => {
  const item = {
    id: "1",
    created_at: "2026-12-04T12:00:00+00:00",
    tool: "read_transcript",
    tier: "read" as const,
    summary: "Synthetic team sync",
    status: "done" as const,
    client: "Claude",
  };

  it("writes one Activity line per read", () => {
    expect(activityLine(item)).toBe(
      "Read the transcript of “Synthetic team sync”",
    );
    expect(activityLine({ ...item, summary: "", status: "refused" })).toBe(
      "Tried to read a transcript",
    );
    expect(
      activityLine({ ...item, tool: "search_transcripts", summary: "plan" }),
    ).toBe("Searched transcripts for “plan”");
    expect(
      activityLine({ ...item, tool: "list_recordings", summary: "" }),
    ).toBe("Listed recordings");
    expect(
      activityLine({ ...item, tool: "list_recordings", summary: "sync" }),
    ).toBe("Listed recordings matching “sync”");
  });

  it("offers the tailnet address only away from this Mac", () => {
    expect(LOCAL_ENDPOINT).toBe("http://127.0.0.1:8787/mcp");
    expect(tailnetEndpoint("https://aether.example")).toBe(
      "https://aether.example/mcp",
    );
    expect(tailnetEndpoint("http://127.0.0.1:8787")).toBeNull();
    expect(tailnetEndpoint("http://localhost:5173")).toBeNull();
    expect(tailnetEndpoint("http://aether.example")).toBeNull();
    expect(tailnetEndpoint("not a url")).toBeNull();
  });
});
