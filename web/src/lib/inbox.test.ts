import { describe, expect, it } from "vitest";
import type { InboxItem } from "./api";
import { itemCopy, itemKey, itemPath, waitingLabel } from "./inbox";

const base = {
  chat_id: "chat-1",
  chat_title: "Synthetic taxes",
  message_id: "answer-1",
  values: 0,
  failed: null,
  created_at: "2026-12-06T12:00:00Z",
} satisfies Partial<InboxItem>;

describe("waiting for you", () => {
  it("says what each item is and where it came from", () => {
    expect(
      itemCopy({
        ...base,
        kind: "memory",
        id: "m",
        text: "Prefers metric units",
      }),
    ).toEqual({
      kind: "Save to your memory?",
      title: "“Prefers metric units”",
      detail: "Suggested in a chat · Synthetic taxes",
    });
    expect(
      itemCopy({ ...base, kind: "form", id: "f", text: "1040.pdf", values: 1 })
        .detail,
    ).toBe("1 value drafted · Synthetic taxes");
    expect(
      itemCopy({
        ...base,
        kind: "form",
        id: "f",
        text: "1040.pdf",
        values: 1204,
      }).detail,
    ).toBe("1,204 values drafted · Synthetic taxes");
    expect(
      itemCopy({
        ...base,
        kind: "edit",
        id: "e",
        text: "Budget.xlsx",
        values: 3,
      }),
    ).toEqual({
      kind: "Changes to review",
      title: "Budget.xlsx",
      detail: "3 changes drafted · Synthetic taxes",
    });
    expect(
      itemCopy({ ...base, kind: "notes", id: "n", text: "Weekly sync" }).kind,
    ).toBe("Meeting notes are ready");
    expect(
      itemCopy({
        ...base,
        kind: "notes",
        id: "n",
        text: "Weekly sync",
        chat_id: null,
        chat_title: null,
        failed: "Notes need a model that runs on this Mac.",
      }),
    ).toEqual({
      kind: "Meeting notes couldn't be written",
      title: "Weekly sync",
      detail: "Notes need a model that runs on this Mac.",
    });
  });

  it("opens the chat at the answer an item came from", () => {
    const item: InboxItem = { ...base, kind: "form", id: "f", text: "x" };
    expect(itemPath(item)).toBe("/c/chat-1#m-answer-1");
    expect(itemPath({ ...item, message_id: null })).toBe("/c/chat-1");
    expect(itemPath({ ...item, chat_id: null })).toBeNull();
    expect(itemKey(item)).toBe("form:f");
  });

  it("counts in words", () => {
    expect(waitingLabel(1)).toBe("1 thing is waiting for you");
    expect(waitingLabel(3)).toBe("3 things are waiting for you");
  });
});
