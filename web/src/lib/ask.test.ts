import { describe, expect, it } from "vitest";
import { ask, useAsking } from "./ask";

const question = { title: "Delete it?", confirm: "Delete" };

describe("ask", () => {
  it("waits for the answer and closes", async () => {
    const answer = ask(question);
    expect(useAsking.getState().asking?.title).toBe("Delete it?");
    useAsking.getState().asking!.answer(true);
    await expect(answer).resolves.toBe(true);
    expect(useAsking.getState().asking).toBeNull();
  });

  it("answers an open question with no when another is asked", async () => {
    const first = ask(question);
    const second = ask({ ...question, title: "And this one?" });
    await expect(first).resolves.toBe(false);
    expect(useAsking.getState().asking?.title).toBe("And this one?");
    useAsking.getState().asking!.answer(false);
    await expect(second).resolves.toBe(false);
  });
});
