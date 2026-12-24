/** "your message", for what the model calls "the user's message". */
export const whose = (source: string) =>
  source.replace(/^(?:the )?user['’]s /i, "your ");

/** What a filled copy is called; that of a photo is a PDF, too. As on the server. */
export const filledName = (filename: string) =>
  filename.replace(/\.(?:pdf|png|jpe?g|gif|webp|heic)$/i, "") + " (filled).pdf";

/** Whether a drafted value is more than fits in one line beside its label. */
export const isLong = (value: string) =>
  value.length > 38 || value.includes("\n");

/** The one source that all of several drafted values have. */
export const commonSource = (fields: { source?: string }[]) => {
  const first = fields.length > 1 ? (fields[0]?.source ?? "") : "";
  return fields.every((f) => f.source === first) ? first : "";
};
