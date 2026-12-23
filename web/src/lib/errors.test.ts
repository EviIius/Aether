import { describe, expect, it } from "vitest";
import type { Bootstrap, Message, Model } from "./api";
import { errorCopy, messageError, stuckModel } from "./errors";

const model = {
  connection_id: "mac",
  model_id: "qwen4:35b",
  display_name: "Qwen4",
};
const connections = [
  { id: "mac", name: "Ollama", base_url: "http://127.0.0.1:11434" },
] as Bootstrap["connections"];
const failed = (code: string, message: string, content = "") =>
  ({ error: { code, message }, model, content }) as Message;

describe("a model that's stuck", () => {
  const waits = failed(
    "runtime_stuck",
    "gemma4:12b-mlx is stuck in Ollama, and qwen4:35b has to wait for it.",
  );
  it("is known by the first word of what the server says", () => {
    expect(stuckModel(waits)).toEqual({
      connection_id: "mac",
      model_id: "gemma4:12b-mlx",
    });
    expect(stuckModel(failed("idle_timeout", "gemma4 is slow."))).toBeNull();
  });
  it("is called what the model list calls it", () => {
    expect(messageError(waits, [], connections)).toBe(
      "gemma4:12b-mlx is stuck in Ollama, and Qwen4 has to wait for it.",
    );
    const named = [
      {
        connection_id: "mac",
        model_id: "gemma4:12b-mlx",
        display_name: "Gemma",
      },
    ] as Model[];
    expect(messageError(waits, named, connections)).toMatch(/^Gemma is stuck/);
  });
  it("may be the one that was asked", () => {
    const itself = failed("runtime_stuck", "qwen4:35b is stuck in Ollama.");
    expect(messageError(itself, [model as Model], connections)).toBe(
      "Qwen4 is stuck in Ollama.",
    );
    expect(messageError(itself, [], connections)).toBe(
      "Qwen4 is stuck in Ollama.",
    );
  });
});

it("only says that something is kept when something was written", () => {
  const error = ["idle_timeout", "qwen4:35b didn't start to answer."] as const;
  expect(messageError(failed(...error), [], connections)).toBe(
    "Qwen4 didn't start to answer. Try again in a moment.",
  );
  expect(messageError(failed(...error, "It was"), [], connections)).toBe(
    errorCopy("idle_timeout", ""),
  );
});
