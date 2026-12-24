import { FileBadge, FileName } from "./AttachmentTile";
import { lazy, Suspense, useState } from "react";
import { FileText, ScanText, X } from "lucide-react";
import { useQueryClient } from "@tanstack/react-query";
import type { Attachment, Model } from "@/lib/api";
import { fileRef, files, openFile, readable } from "@/lib/files";
import { contextBudget } from "@/lib/context-budget";
import { IconButton } from "@/components/app/IconButton";
const DocumentSheet = lazy(() => import("./DocumentSheet"));

/** "12 pages · 3 scanned · fillable form · ≈4,200 tokens"; a small card leaves the tokens
 * out, there they'd be cut off. */
function summary(
  meta: Attachment["document"],
  name: string,
  small: boolean,
): string {
  const suffix = name.slice(name.lastIndexOf(".")).toLowerCase();
  const count = (one: string, many: string) =>
    `${meta!.pages!.toLocaleString()} ${meta!.pages === 1 ? one : many}`;
  const parts = [
    /^\.xls[xm]$/.test(suffix)
      ? "Excel workbook"
      : /^\.ppt[xm]$/.test(suffix)
        ? meta?.pages != null
          ? count("slide", "slides")
          : "PowerPoint deck"
        : meta?.pages != null
          ? count("page", "pages")
          : "Word document",
  ];
  if (meta?.recognized_pages)
    parts.push(`${meta.recognized_pages.toLocaleString()} scanned`);
  if (meta?.form_fields) parts.push("fillable form");
  if (!small) parts.push(`≈${meta?.token_estimate.toLocaleString()} tokens`);
  return parts.join(" · ");
}

export function DocumentChip({
  attachment,
  model,
  onRemove,
  fixture,
  reserve,
  compact = false,
}: {
  attachment: Attachment;
  model?: Model;
  onRemove?: () => void;
  fixture?: { text: string } | "loading" | "error";
  reserve?: number;
  compact?: boolean;
}) {
  const [open, setOpen] = useState(false);
  const client = useQueryClient();
  const meta = attachment.document;
  const openable = !fixture && readable(attachment.filename);
  // The file itself opens in the reader; a document attached before Aether kept originals
  // (or a design-page sample) shows the text Aether read instead.
  const show = async () => {
    if (!openable) return setOpen(true);
    // Picked by name, it's that file; once that's deleted, the chat's own copy is left.
    for (const ref of [attachment.origin, fileRef.attachment(attachment.id)]) {
      if (!ref) continue;
      try {
        await client.fetchQuery({
          queryKey: ["file-info", ref],
          queryFn: () => files.info(ref),
          retry: false,
          staleTime: 0,
        });
        return void openFile(ref, attachment.filename);
      } catch {
        /* The next one, or the text Aether read. */
      }
    }
    setOpen(true);
  };
  const budget = contextBudget(model, reserve);
  const tooLarge = (meta?.token_estimate ?? 0) > budget.available;
  return (
    <>
      <div
        data-slot="document-chip"
        className={
          compact
            ? "attachment-file-card attachment-document-card"
            : `mb-2 flex max-w-full items-center gap-2 rounded-lg border p-2 ${tooLarge ? "border-warning text-warning" : "border-line bg-surface-2"}`
        }
        data-attachment-tile={compact || undefined}
        data-issue={tooLarge ? "warning" : undefined}
      >
        {compact ? (
          <FileBadge name={attachment.filename} kind="document" />
        ) : (
          <FileText className="size-4 shrink-0" aria-hidden />
        )}
        <button
          type="button"
          className={
            compact
              ? "attachment-audio-open"
              : "min-h-11 min-w-0 flex-1 text-left text-xs"
          }
          aria-label={
            openable
              ? `Open ${attachment.filename}`
              : `Review document ${attachment.filename}`
          }
          onClick={() => void show()}
        >
          {compact ? (
            <FileName name={attachment.filename} />
          ) : (
            <span className="block truncate font-medium">
              {attachment.filename}
            </span>
          )}
          <span
            className={
              compact ? "attachment-meta" : "block break-words text-fg-2"
            }
          >
            {summary(meta, attachment.filename, compact)}
          </span>
          {!compact && tooLarge && (
            <span className="block break-words text-warning">
              About {meta?.token_estimate.toLocaleString()} input tokens exceeds
              the {budget.available.toLocaleString()}-token input allowance.{" "}
              {budget.reserve.toLocaleString()} tokens are reserved for the
              response. Choose a model with a larger context or lower Max output
              tokens in Chat controls.
            </span>
          )}
        </button>
        {openable && (
          <IconButton
            type="button"
            className={compact ? "attachment-card-menu" : undefined}
            label={`What Aether read from ${attachment.filename}`}
            onClick={() => setOpen(true)}
          >
            <ScanText />
          </IconButton>
        )}
        {onRemove && (
          <IconButton
            type="button"
            className={compact ? "attachment-remove" : undefined}
            label={`Remove ${attachment.filename}`}
            onClick={onRemove}
          >
            <X />
          </IconButton>
        )}
      </div>
      {open && (
        <Suspense fallback={<p role="status">Opening document…</p>}>
          <DocumentSheet
            attachment={attachment}
            open={open}
            onOpenChange={setOpen}
            fixture={fixture}
          />
        </Suspense>
      )}
    </>
  );
}
