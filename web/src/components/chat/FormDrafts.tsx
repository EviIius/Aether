import { ArrowDownToLine } from "lucide-react";
import { boxKind, Value, ValueCard, Values, valuesCopy } from "./ValueCard";
import { KINDS, kindOf } from "@/components/files/kinds";
import { Button } from "@/components/ui/button";
import { useAnswerCards } from "@/hooks/useAnswerCards";
import { useCard, useCardRows } from "@/hooks/useCardRows";
import { api, type AgentStep, type FormDraft } from "@/lib/api";
import { fileRef, openFile } from "@/lib/files";
import { commonSource, filledName, whose } from "@/lib/forms";

/** How often this answer drafted values for a form. */
export const drafted = (steps: AgentStep[]) =>
  steps.filter((s) => s.tool === "fill_form" && s.status === "done").length;

/** `fill_form` is a write tool: the model only drafts values. Each one is a row the user can
 * untick or change here, and only Save fills a copy of the form. The original is never
 * changed and nothing is ever submitted. */
export function FormDrafts({
  messageId,
  made,
  live,
  preview,
}: {
  messageId: string;
  /** How often the answer drafted values: more of them, and the card is read again. */
  made: number;
  live?: boolean;
  /** Only for /design: drafts instead of asking the server. */
  preview?: FormDraft[];
}) {
  const { cards, around } = useAnswerCards(
    ["form-drafts", messageId],
    () =>
      api<FormDraft[]>(
        `/forms/drafts?message_id=${encodeURIComponent(messageId)}`,
      ),
    { made, live, preview },
  );
  if (!cards.length) return null;
  return (
    <div {...around}>
      {cards.map((draft) => (
        <Draft
          key={draft.id}
          draft={draft}
          messageId={messageId}
          preview={!!preview}
        />
      ))}
    </div>
  );
}

function Draft({
  draft,
  messageId,
  preview,
}: {
  draft: FormDraft;
  messageId: string;
  preview: boolean;
}) {
  const { row, set, send } = useCardRows(
    draft,
    "form-drafts",
    messageId,
    preview,
  );
  const { busy, act } = useCard("form-drafts", messageId);
  const field = new Map(draft.fields.map((f) => [f.name, f]));
  const kept = draft.fields.filter((f) => row(f).keep);
  const paged = new Set(draft.fields.map((f) => f.page)).size > 1;
  // Said once when it's the same for all of them.
  const source = commonSource(draft.fields);
  const kind = kindOf(draft.filename);
  const { Icon } = KINDS[kind];

  if (draft.status === "saved")
    return (
      <ValueCard
        name={`Filled copy of ${draft.filename}`}
        state="applied"
        kind="pdf"
        Icon={KINDS.pdf.Icon}
        title={filledName(draft.filename)}
        about={
          draft.base
            ? `${valuesCopy(draft.filled)} added to your copy`
            : `${valuesCopy(draft.filled)} filled in`
        }
        note="Check it before you use it. Nothing was sent anywhere."
        foot={
          <>
            <Button variant="outline" asChild>
              <a
                href={`/api/forms/drafts/${draft.id}/file`}
                download
                aria-label={`Download ${filledName(draft.filename)}`}
              >
                <ArrowDownToLine aria-hidden />
                Download
              </a>
            </Button>
            <Button
              variant="outline"
              onClick={() =>
                openFile(fileRef.form(draft.id), filledName(draft.filename))
              }
            >
              Open
            </Button>
          </>
        }
      />
    );
  if (draft.status === "dismissed")
    return (
      <p className="edit-note" data-state="dismissed">
        <span>
          {draft.next
            ? `The values for ${draft.filename} went on to the newer draft.`
            : `Discarded the drafted values for ${draft.filename}.`}
        </span>
        {!draft.next && (
          <button
            type="button"
            disabled={busy}
            onClick={() => act(`/forms/drafts/${draft.id}/restore`)}
          >
            Bring back
          </button>
        )}
      </p>
    );
  return (
    <ValueCard
      name={`Review values for ${draft.filename}`}
      state="pending"
      kind={kind}
      Icon={Icon}
      title={draft.filename}
      about={`${valuesCopy(draft.fields.length)} to review`}
      // A mark is about the drafted value: once it's changed, the value is the user's own.
      marked={
        draft.fields.filter((f) => f.check && row(f).value === f.value).length
      }
      note={
        (source ? `All from ${whose(source)}. ` : "") +
        (draft.base
          ? "Saving adds these to the copy you saved before; the rest of it stays, and nothing is submitted."
          : "Saving fills a copy; the original stays as it is and nothing is submitted.")
      }
      foot={
        <>
          <Button
            variant="ghost"
            disabled={busy}
            onClick={() => act(`/forms/drafts/${draft.id}/dismiss`)}
          >
            Discard
          </Button>
          <Button
            disabled={busy || kept.length === 0}
            onClick={() =>
              act(`/forms/drafts/${draft.id}/save`, {
                values: kept.map((f) => ({
                  name: f.name,
                  value: row(f).value,
                })),
              })
            }
          >
            Save filled copy
          </Button>
        </>
      }
    >
      <Values
        verb="Fill"
        row={(name) => row(field.get(name)!)}
        set={(name, change) => set(field.get(name)!, change)}
        onLeave={send}
        values={draft.fields.map((f): Value => ({
          id: f.name,
          label: f.label,
          place: paged && `page ${f.page}`,
          source: source ? false : f.source,
          check: f.check,
          drafted: f.value,
          kind:
            f.kind === "checkbox"
              ? boxKind(f.value)
              : f.kind === "text"
                ? "text"
                : "choice",
          // The words printed beside it on the form, e.g. "Yes" for "1".
          choices: f.options?.map((value, index) => ({
            value,
            label: f.option_labels?.[index] || value,
          })),
          longest: f.max_length,
        }))}
      />
    </ValueCard>
  );
}
