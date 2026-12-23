import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Check,
  ClipboardPen,
  Download,
  FileText,
  TriangleAlert,
} from "lucide-react";
import { toast } from "sonner";
import { Tick } from "./FileDrafts";
import { Button } from "@/components/ui/button";
import { fileRef, openFile } from "@/lib/files";
import { commonSource, isLong, whose } from "@/lib/forms";
import { Input } from "@/components/ui/input";
import { Switch } from "@/components/ui/switch";
import {
  api,
  type AgentStep,
  type FormDraft,
  type FormDraftField,
} from "@/lib/api";

/** Whether this answer drafted values for a form that the user should review. */
export function drafted(steps: AgentStep[]) {
  return steps.some((s) => s.tool === "fill_form" && s.status === "done");
}

type Row = { keep: boolean; value: string };

/** `fill_form` is a write tool: the model only drafts values. Each one is a row the user can
 * untick or edit here, and only Save fills a copy of the form. The original is never
 * changed and nothing is ever submitted. */
export function FormDrafts({
  messageId,
  preview,
}: {
  messageId: string;
  /** Only for /design: drafts instead of asking the server. */
  preview?: FormDraft[];
}) {
  const state = useQuery({
    queryKey: ["form-drafts", messageId],
    queryFn: () =>
      api<FormDraft[]>(
        `/forms/drafts?message_id=${encodeURIComponent(messageId)}`,
      ),
    enabled: !preview,
  });
  const drafts = preview ?? state.data;
  if (!drafts?.length) return null;
  return (
    <div className="mt-2 space-y-3">
      {drafts.map((draft) => (
        <Draft key={draft.id} draft={draft} messageId={messageId} />
      ))}
    </div>
  );
}

function Draft({ draft, messageId }: { draft: FormDraft; messageId: string }) {
  const query = useQueryClient();
  const [rows, setRows] = useState<Record<string, Row>>(() =>
    Object.fromEntries(
      draft.fields.map((f) => [f.name, { keep: true, value: f.value }]),
    ),
  );
  const [busy, setBusy] = useState(false);
  const kept = draft.fields.filter((f) => rows[f.name]?.keep);
  const paged = new Set(draft.fields.map((f) => f.page)).size > 1;
  // Said once when it's the same for all of them.
  const source = commonSource(draft.fields);
  // A mark is about the drafted value: once it's edited, the value is the user's own.
  const marked = draft.fields.filter(
    (f) => f.check && rows[f.name]?.value === f.value,
  ).length;
  const act = async (work: () => Promise<unknown>) => {
    setBusy(true);
    try {
      await work();
    } catch (error) {
      toast.error(
        error instanceof Error && error.message
          ? error.message
          : "Something went wrong. Try again.",
      );
    } finally {
      setBusy(false);
      void query.invalidateQueries({ queryKey: ["form-drafts", messageId] });
      void query.invalidateQueries({ queryKey: ["inbox"] });
    }
  };
  const set = (name: string, change: Partial<Row>) =>
    setRows((current) => ({
      ...current,
      [name]: { ...current[name]!, ...change },
    }));

  if (draft.status === "saved")
    return (
      <section
        className="inset-group form-draft"
        data-state="saved"
        aria-label={`Filled copy of ${draft.filename}`}
      >
        <div className="inset-row">
          <span className="inset-row-text">
            <span className="inset-row-title flex items-center gap-2">
              <Check className="size-4 shrink-0 text-success" aria-hidden />
              Filled copy saved
            </span>
            <span className="inset-row-hint">
              {draft.filled} {draft.filled === 1 ? "value" : "values"}{" "}
              {draft.base ? "added to your copy" : "in a copy"} of{" "}
              {draft.filename}. Check it before you use it; nothing was sent
              anywhere.
            </span>
          </span>
          <Button
            variant="outline"
            size="sm"
            onClick={() =>
              openFile(fileRef.form(draft.id), `${draft.filename} (filled)`)
            }
          >
            <FileText aria-hidden />
            Open
          </Button>
          <Button asChild variant="outline" size="sm">
            <a href={`/api/forms/drafts/${draft.id}/file`} download>
              <Download aria-hidden />
              Download
            </a>
          </Button>
        </div>
      </section>
    );
  if (draft.status === "dismissed")
    return (
      <p className="form-draft-note" data-state="dismissed">
        {draft.next
          ? `The values for ${draft.filename} went on to the newer draft.`
          : `Discarded the drafted values for ${draft.filename}.`}
      </p>
    );
  return (
    <section
      className="inset-group form-draft"
      data-state="pending"
      aria-label={`Review values for ${draft.filename}`}
    >
      <header className="inset-row">
        <span className="inset-row-text">
          <span className="inset-row-title flex items-center gap-2">
            <ClipboardPen className="size-4 shrink-0 text-brand" aria-hidden />
            Review before filling {draft.filename}
          </span>
          <span className="inset-row-hint">
            {marked > 0 &&
              `${marked} ${marked === 1 ? "value is" : "values are"} marked to check. `}
            {source && `All from ${whose(source)}. `}
            {draft.base
              ? "Untick or edit anything. Saving adds these to the copy you saved before; the rest of it stays, and nothing is submitted."
              : "Untick or edit anything. Saving fills a copy; the original stays as it is and nothing is submitted."}
          </span>
        </span>
      </header>
      <ul className="form-draft-fields" aria-label="Drafted values">
        {draft.fields.map((field) => (
          <FieldRow
            key={field.name}
            field={field}
            paged={paged}
            sourced={!source}
            row={rows[field.name]!}
            onChange={(change) => set(field.name, change)}
          />
        ))}
      </ul>
      <footer className="form-draft-actions">
        <Button
          disabled={busy || kept.length === 0}
          onClick={() =>
            act(() =>
              api(`/forms/drafts/${draft.id}/save`, {
                values: kept.map((f) => ({
                  name: f.name,
                  value: rows[f.name]!.value,
                })),
              }),
            )
          }
        >
          Save filled copy
        </Button>
        <Button
          variant="ghost"
          disabled={busy}
          onClick={() =>
            act(() => api(`/forms/drafts/${draft.id}/dismiss`, {}))
          }
        >
          Discard
        </Button>
      </footer>
    </section>
  );
}

function FieldRow({
  field,
  paged,
  sourced,
  row,
  onChange,
}: {
  field: FormDraftField;
  /** The form has values on more than one page. */
  paged: boolean;
  /** Its source is worth saying: they don't all have the same one. */
  sourced: boolean;
  row: Row;
  onChange: (change: Partial<Row>) => void;
}) {
  const id = `form-field-${field.number}-${field.name.replace(/\W+/g, "-")}`;
  const options = field.options ?? [];
  // Shown until the value is edited: the checks were about what the model drafted.
  const check = field.check && row.value === field.value ? field.check : "";
  const described = check ? `${id}-check` : undefined;
  const wide = field.kind === "text" && isLong(field.value);
  const meta = [
    paged && `page ${field.page}`,
    sourced && field.source && `from ${whose(field.source)}`,
  ].filter(Boolean);
  return (
    <li
      className="form-draft-field"
      data-kept={row.keep || undefined}
      data-check={check ? "" : undefined}
      data-wide={wide || undefined}
    >
      <Tick
        checked={row.keep}
        aria-label={`Fill ${field.label}`}
        onChange={(e) => onChange({ keep: e.target.checked })}
      />
      <span className="min-w-0 flex-1">
        <label htmlFor={id} className="form-draft-label">
          {field.label}
        </label>
        {meta.length > 0 && (
          <span className="form-draft-meta">{meta.join(" · ")}</span>
        )}
        {check && (
          <span id={described} className="form-draft-check">
            <TriangleAlert aria-hidden />
            Check: {check}
          </span>
        )}
      </span>
      {field.kind === "checkbox" ? (
        <Switch
          id={id}
          aria-describedby={described}
          checked={row.value === "Yes"}
          disabled={!row.keep}
          onCheckedChange={(checked) =>
            onChange({ value: checked ? "Yes" : "No" })
          }
        />
      ) : wide ? (
        <textarea
          id={id}
          aria-describedby={described}
          value={row.value}
          maxLength={field.max_length ?? 2000}
          disabled={!row.keep}
          rows={Math.min(5, Math.ceil(field.value.length / 60) + 1)}
          onChange={(e) => onChange({ value: e.target.value })}
          className="form-draft-input form-draft-area"
        />
      ) : field.kind === "text" ? (
        <Input
          id={id}
          aria-describedby={described}
          value={row.value}
          maxLength={field.max_length ?? 2000}
          disabled={!row.keep}
          onChange={(e) => onChange({ value: e.target.value })}
          className="form-draft-input"
        />
      ) : (
        <select
          id={id}
          aria-describedby={described}
          value={row.value}
          disabled={!row.keep}
          onChange={(e) => onChange({ value: e.target.value })}
          className="form-draft-input form-draft-select"
        >
          {options.map((option, index) => (
            <option key={option} value={option}>
              {/* The words printed beside it on the form, e.g. "Yes" for "1". */}
              {field.option_labels?.[index] || option}
            </option>
          ))}
        </select>
      )}
    </li>
  );
}
