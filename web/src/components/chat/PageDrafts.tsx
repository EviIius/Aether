import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, Globe, Lock, TriangleAlert, X } from "lucide-react";
import { toast } from "sonner";
import { Tick } from "./FileDrafts";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Switch } from "@/components/ui/switch";
import {
  api,
  type AgentStep,
  type PageDraft,
  type PageDraftField,
} from "@/lib/api";
import { useUI } from "@/stores/ui";
import { revealBrowser } from "@/lib/browser";
import { whose } from "@/lib/forms";

/** Whether this answer drafted values for the page in Aether's browser. */
export function draftedPage(steps: AgentStep[]) {
  return steps.some((s) => s.tool === "fill_page" && s.status === "done");
}

type Row = { keep: boolean; value: string };

function where(url: string) {
  try {
    return new URL(url).hostname;
  } catch {
    return url;
  }
}

/** `fill_page` only drafts. Each value is a row the user can untick or edit, and only
 * Type into page types the ones kept, into that page, after the server checks the page
 * is still the one that was read. Aether never presses the page's buttons for them. */
export function PageDrafts({
  messageId,
  preview,
}: {
  messageId: string;
  /** Only for /design: drafts instead of asking the server. */
  preview?: PageDraft[];
}) {
  const state = useQuery({
    queryKey: ["page-drafts", messageId],
    queryFn: () =>
      api<PageDraft[]>(
        `/browser/drafts?message_id=${encodeURIComponent(messageId)}`,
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

function ShowPage() {
  return (
    <Button
      variant="outline"
      size="sm"
      onClick={() => useUI.getState().set({ browser: true })}
    >
      <Globe aria-hidden />
      Show the page
    </Button>
  );
}

function Draft({ draft, messageId }: { draft: PageDraft; messageId: string }) {
  const query = useQueryClient();
  const key = (f: PageDraftField) => String(f.number);
  const [rows, setRows] = useState<Record<string, Row>>(() =>
    Object.fromEntries(
      draft.fields.map((f) => [key(f), { keep: true, value: f.value }]),
    ),
  );
  const [busy, setBusy] = useState(false);
  const kept = draft.fields.filter((f) => rows[key(f)]?.keep);
  const marked = draft.fields.filter(
    (f) => f.check && rows[key(f)]?.value === f.value,
  ).length;
  const page = draft.title || where(draft.url);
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
      void query.invalidateQueries({ queryKey: ["page-drafts", messageId] });
    }
  };
  const set = (name: string, change: Partial<Row>) =>
    setRows((current) => ({
      ...current,
      [name]: { ...current[name]!, ...change },
    }));
  const sensitive = draft.sensitive ?? [];
  const typed = draft.typed ?? [];
  const secrets = sensitive.length > 0 && (
    <p className="form-draft-note">
      <Lock aria-hidden className="mr-1 inline size-3.5" />
      Type these yourself in Aether's browser:{" "}
      {sensitive.map((s) => s.label).join(", ")}.
    </p>
  );

  if (draft.status === "typed") {
    const done = typed.filter((t) => t.ok).length;
    return (
      <section
        className="inset-group form-draft"
        data-state="typed"
        aria-label={`Typed into ${page}`}
      >
        <div className="inset-row">
          <span className="inset-row-text">
            <span className="inset-row-title flex items-center gap-2">
              <Check className="size-4 shrink-0 text-success" aria-hidden />
              Typed {done} {done === 1 ? "value" : "values"} into {page}
            </span>
            <span className="inset-row-hint">
              Check the page, then press its buttons yourself. Nothing was
              submitted.
            </span>
          </span>
          <ShowPage />
        </div>
        {typed.some((t) => !t.ok) && (
          <ul className="form-draft-fields" aria-label="Not typed">
            {typed
              .filter((t) => !t.ok)
              .map((t) => (
                <li key={t.number} className="form-draft-field">
                  <X className="size-4 shrink-0 text-fg-3" aria-hidden />
                  <span className="min-w-0 flex-1">
                    <span className="form-draft-label">{t.label}</span>
                    <span className="form-draft-meta">
                      Not typed: {t.problem}
                    </span>
                  </span>
                </li>
              ))}
          </ul>
        )}
        {secrets}
      </section>
    );
  }
  if (draft.status === "dismissed")
    return (
      <p className="form-draft-note" data-state="dismissed">
        Discarded the drafted values for {page}.
      </p>
    );
  return (
    <section
      className="inset-group form-draft"
      data-state="pending"
      aria-label={`Review values for ${page}`}
    >
      <header className="inset-row">
        <span className="inset-row-text">
          <span className="inset-row-title flex items-center gap-2">
            <Globe className="size-4 shrink-0 text-brand" aria-hidden />
            Review before typing into {page}
          </span>
          <span className="inset-row-hint">
            {marked > 0 &&
              `${marked} ${marked === 1 ? "value is" : "values are"} marked to check. `}
            Untick or edit anything. Aether types only what you keep, and you
            press the page's buttons yourself.
          </span>
        </span>
        <ShowPage />
      </header>
      <ul className="form-draft-fields" aria-label="Drafted values">
        {draft.fields.map((field) => (
          <FieldRow
            key={key(field)}
            field={field}
            row={rows[key(field)]!}
            onChange={(change) => set(key(field), change)}
          />
        ))}
      </ul>
      {secrets}
      <footer className="form-draft-actions">
        <Button
          disabled={busy || kept.length === 0}
          onClick={() =>
            act(() => {
              revealBrowser(); // Watch the values go in, beside the chat.
              return api(`/browser/drafts/${draft.id}/type`, {
                values: kept.map((f) => ({
                  number: f.number,
                  value: rows[key(f)]!.value,
                })),
              });
            })
          }
        >
          Type into page
        </Button>
        <Button
          variant="ghost"
          disabled={busy}
          onClick={() =>
            act(() => api(`/browser/drafts/${draft.id}/dismiss`, {}))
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
  row,
  onChange,
}: {
  field: PageDraftField;
  row: Row;
  onChange: (change: Partial<Row>) => void;
}) {
  const id = `page-field-${field.number}`;
  const check = field.check && row.value === field.value ? field.check : "";
  const described = check ? `${id}-check` : undefined;
  const choices = (field.options ?? [])
    .map((option, index) => field.option_labels?.[index] || option)
    .filter(Boolean);
  return (
    <li
      className="form-draft-field"
      data-kept={row.keep || undefined}
      data-check={check ? "" : undefined}
    >
      <Tick
        checked={row.keep}
        aria-label={`Type ${field.label}`}
        onChange={(e) => onChange({ keep: e.target.checked })}
      />
      <span className="min-w-0 flex-1">
        <label htmlFor={id} className="form-draft-label">
          {field.label}
        </label>
        {(field.section || field.source) && (
          <span className="form-draft-meta">
            {[field.section, field.source && `from ${whose(field.source)}`]
              .filter(Boolean)
              .join(" · ")}
          </span>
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
      ) : field.kind === "select" || field.kind === "radio" ? (
        <select
          id={id}
          aria-describedby={described}
          value={row.value}
          disabled={!row.keep}
          onChange={(e) => onChange({ value: e.target.value })}
          className="form-draft-input form-draft-select"
        >
          {choices.map((choice) => (
            <option key={choice} value={choice}>
              {choice}
            </option>
          ))}
        </select>
      ) : (
        <Input
          id={id}
          aria-describedby={described}
          value={row.value}
          maxLength={field.max_length ?? 2000}
          disabled={!row.keep}
          onChange={(e) => onChange({ value: e.target.value })}
          className="form-draft-input"
        />
      )}
    </li>
  );
}
