import { ArrowDownToLine, FileSpreadsheet, FileText } from "lucide-react";
import type { Message } from "@/lib/api";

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

/** The answer's title as the server names the file: its first top-level heading. */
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

/** Files the user asked for ("make this a Word doc"), made from the answer on download. */
export function AnswerFiles({ message }: { message: Message }) {
  const files = message.files ?? [];
  if (
    !files.length ||
    message.role !== "assistant" ||
    !message.content.trim() ||
    (message.status !== "complete" && message.status !== "stopped")
  )
    return null;
  const title = answerTitle(message.content);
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
          <a
            key={kind}
            className="answer-file"
            data-kind={kind}
            href={downloadUrl(message, kind)}
            download
            aria-label={`Download ${title || "this answer"} as ${spoken}`}
          >
            <span className="answer-file-icon" aria-hidden>
              <Icon />
            </span>
            <span className="answer-file-text">
              <span className="answer-file-name">{title || "This answer"}</span>
              <span className="answer-file-meta">
                {label} · .{kind}
              </span>
            </span>
            <span className="answer-file-action" aria-hidden>
              <ArrowDownToLine />
              <span>Download</span>
            </span>
          </a>
        );
      })}
    </div>
  );
}
