import { Fragment } from "react";
import { ArrowDownToLine, FileSpreadsheet, FileText } from "lucide-react";
import type { Message } from "@/lib/api";
import { fileRef, openFile } from "@/lib/files";

type Kind = "docx" | "xlsx";

const KINDS: Record<
  Kind,
  { label: string; spoken: string; Icon: typeof FileText }
> = {
  docx: { label: "Word document", spoken: "a Word document", Icon: FileText },
  xlsx: {
    label: "Excel workbook",
    spoken: "an Excel workbook",
    Icon: FileSpreadsheet,
  },
};

/** The answer's title: its first top-level heading. Its files are called after it when the
 * answer has no name of its own (server/app/office/naming.py). */
export function answerTitle(content: string): string {
  const lines = content.split("\n");
  let fenced = false;
  const headings: [number, string][] = [];
  for (const line of lines) {
    if (/^\s{0,3}(```|~~~)/.test(line)) fenced = !fenced;
    const heading = !fenced && /^\s{0,3}(#{1,6})\s+(.*?)\s*#*\s*$/.exec(line);
    if (heading) headings.push([heading[1]!.length, heading[2]!]);
  }
  const top = headings.find(([level]) => level === 1) ?? headings[0];
  return (top?.[1] ?? "")
    .replace(/[*_`~]/g, "")
    .replace(/\[([^\]]+)\]\([^)]*\)/g, "$1")
    .trim();
}

/** Whether an answer has a Markdown table, so it can be an Excel workbook. */
export function hasTable(content: string): boolean {
  return /^\s*\|?.*\|.*\n\s*\|?\s*:?-+:?\s*(\|\s*:?-+:?\s*)*\|?\s*$/m.test(
    content,
  );
}

export function downloadUrl(message: Pick<Message, "id">, kind: Kind) {
  return `/api/messages/${message.id}/download?format=${kind}`;
}

const DAY = /^\d{4}-\d{2}-\d{2}/;

/** A name whose words are joined by underscores breaks after one of them, and never in the
 * day it ends with. */
export function Breakable({ name }: { name: string }) {
  const parts = name.split(/(?<=_)/);
  return (
    <>
      {parts.map((part, index) => (
        <Fragment key={index}>
          {index > 0 && <wbr />}
          {DAY.test(part) ? (
            <span className="whitespace-nowrap">{part}</span>
          ) : (
            part
          )}
        </Fragment>
      ))}
    </>
  );
}

/** The files of an answer that's a document (notes, "make this a Word doc"): open one to read
 * and edit it in Aether, or download it. */
export function AnswerFiles({ message }: { message: Message }) {
  const files = message.files ?? [];
  if (
    !files.length ||
    message.role !== "assistant" ||
    !message.content.trim() ||
    (message.status !== "complete" && message.status !== "stopped")
  )
    return null;
  const title = message.document?.name ?? answerTitle(message.content);
  return (
    <div
      role="group"
      aria-label="Files from this answer"
      data-slot="answer-files"
      className="answer-files"
    >
      {files.map((kind) => {
        const { label, spoken, Icon } = KINDS[kind];
        return (
          <div key={kind} className="answer-file" data-kind={kind}>
            <button
              type="button"
              className="answer-file-open"
              aria-label={`Open ${title || "this answer"} as ${spoken}`}
              onClick={() =>
                openFile(
                  fileRef.answer(message.id, kind),
                  `${title || "Answer"}.${kind}`,
                )
              }
            >
              <span className="answer-file-icon" aria-hidden>
                <Icon />
              </span>
              <span className="answer-file-text">
                <span className="answer-file-name">
                  <Breakable name={title || "This answer"} />
                </span>
                <span className="answer-file-meta">
                  {label} · .{kind}
                </span>
              </span>
            </button>
            <a
              className="answer-file-action"
              href={downloadUrl(message, kind)}
              download
              aria-label={`Download ${title || "this answer"} as ${spoken}`}
            >
              <ArrowDownToLine aria-hidden />
              <span aria-hidden>Download</span>
            </a>
          </div>
        );
      })}
    </div>
  );
}
