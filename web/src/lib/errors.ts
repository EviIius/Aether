import type { Message, Model, Bootstrap } from "./api";

export type StuckModel = { connection_id: string; model_id: string };
/** The model that's stuck in Ollama and kept this answer from being written. The server's
 * sentence begins with its name (server/app/providers/runners.py). */
export function stuckModel(
  message: Pick<Message, "error" | "model">,
): StuckModel | null {
  const model_id = message.error?.message.split(" ")[0];
  return message.error?.code === "runtime_stuck" && model_id && message.model
    ? { connection_id: message.model.connection_id, model_id }
    : null;
}

export function errorCopy(
  code: string,
  detail: string,
  model?: Model | null,
  connection?: Bootstrap["connections"][number],
  context?: number,
) {
  const name = connection?.name ?? "Ollama",
    host = connection?.base_url ?? "the configured address",
    title = model?.display_name ?? "This model",
    n = context ?? model?.context_length ?? 8192;
  const copy: Record<string, string> = {
    preset_name_taken:
      "A preset with this name already exists. Choose another name.",
    document_no_text:
      "This PDF has no selectable text, and no text could be recognized in it.",
    document_unseen:
      "This PDF is a scan, and the Mac's text recognition didn't work just now. Try again in a minute.",
    document_encrypted:
      "This file is locked with a password. Take the password off, then add it again.",
    document_old:
      "This is an older kind of Office file. Save it as .docx, .xlsx or .pptx in Office, then add it again.",
    document_unreadable: "Couldn't read this file. It may be damaged.",
    document_too_large: "Documents can be up to 50 MB and 1,500 pages.",
    document_timeout: "This document took too long to read.",
    image_unreadable:
      "Couldn't open this image. Export it as a JPEG or PNG and try again.",
    image_dimensions: "This image is too large to open.",
    runtime_unreachable: `Can't reach ${name} at ${host}. Is it running?`,
    model_not_found: `${title} isn't available on ${name} anymore.`,
    reasoning_unsupported:
      "This model doesn't offer that thinking level. Choose a supported level or Model default in Tools.",
    model_load_failed: `${name} couldn't load ${title}, most likely not enough memory. Eject other models or pick a smaller one.`,
    context_overflow: `This chat is longer than ${title}'s context window (${n} tokens).`,
    idle_timeout: "The model stopped responding. The partial answer is kept.",
    no_answer: `${title} didn't start to answer. Try again in a moment.`,
    runtime_stuck: detail
      ? `${detail} is stuck in ${name}, and ${title} has to wait for it.`
      : `${title} is stuck in ${name}.`,
    interrupted: "Interrupted because the server restarted.",
    provider_error: `${name} returned an error: ${detail}`,
  };
  return copy[code] ?? "Something went wrong. Try again.";
}
export function messageError(
  message: Message,
  models: Model[],
  connections: Bootstrap["connections"],
) {
  const model =
    models.find(
      (m) =>
        m.model_id === message.model?.model_id &&
        m.connection_id === message.model?.connection_id,
    ) ??
    (message.model
      ? ({ display_name: message.model.display_name } as Model)
      : undefined);
  const { code = "provider_error", message: detail = "" } = message.error ?? {};
  const stuck = stuckModel(message);
  const held = models.find(
    (m) =>
      m.model_id === stuck?.model_id && m.connection_id === stuck.connection_id,
  );
  return errorCopy(
    code === "idle_timeout" && !message.content.trim() ? "no_answer" : code,
    stuck
      ? stuck.model_id === message.model?.model_id
        ? ""
        : (held?.display_name ?? stuck.model_id)
      : detail,
    model,
    connections.find((c) => c.id === message.model?.connection_id),
    message.stats?.context_length,
  );
}

export function failureCopy(error: unknown) {
  return errorCopy(
    error && typeof error === "object" && "code" in error
      ? String(error.code)
      : "unknown",
    "",
  );
}
export function failureDetail(error: unknown) {
  return error instanceof Error ? error.message : String(error);
}
