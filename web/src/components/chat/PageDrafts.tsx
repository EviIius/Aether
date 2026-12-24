import { Globe, Lock, X } from "lucide-react";
import { boxKind, Value, ValueCard, Values, valuesCopy } from "./ValueCard";
import { Button } from "@/components/ui/button";
import { useAnswerCards } from "@/hooks/useAnswerCards";
import { useCard, useCardRows } from "@/hooks/useCardRows";
import { api, type AgentStep, type PageDraft } from "@/lib/api";
import { revealBrowser } from "@/lib/browser";
import { useUI } from "@/stores/ui";

/** How often this answer drafted values for the page in Aether's browser. */
export const draftedPage = (steps: AgentStep[]) =>
  steps.filter((s) => s.tool === "fill_page" && s.status === "done").length;

function where(url: string) {
  try {
    return new URL(url).hostname;
  } catch {
    return url;
  }
}

/** `fill_page` only drafts. Each value is a row the user can untick or change, and only
 * Type into page types the ones kept, into that page, after the server checks the page
 * is still the one that was read. Aether never presses the page's buttons for them. */
export function PageDrafts({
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
  preview?: PageDraft[];
}) {
  const { cards, around } = useAnswerCards(
    ["page-drafts", messageId],
    () =>
      api<PageDraft[]>(
        `/browser/drafts?message_id=${encodeURIComponent(messageId)}`,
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

function ShowPage() {
  return (
    <Button
      variant="outline"
      size="sm"
      className="edit-look"
      aria-label="Show the page"
      onClick={() => useUI.getState().set({ browser: true })}
    >
      Show page
    </Button>
  );
}

function Draft({
  draft,
  messageId,
  preview,
}: {
  draft: PageDraft;
  messageId: string;
  preview: boolean;
}) {
  const { row, set, send } = useCardRows(
    draft,
    "page-drafts",
    messageId,
    preview,
  );
  const { busy, act } = useCard("page-drafts", messageId);
  const field = new Map(draft.fields.map((f) => [String(f.number), f]));
  const kept = draft.fields.filter((f) => row(f).keep);
  const page = draft.title || where(draft.url);
  const sensitive = draft.sensitive ?? [];
  const typed = draft.typed ?? [];
  const secrets = sensitive.length > 0 && (
    <p>
      <Lock aria-hidden />
      Type these yourself in Aether's browser:{" "}
      {sensitive.map((s) => s.label).join(", ")}.
    </p>
  );

  if (draft.status === "typed") {
    const missed = typed.filter((t) => !t.ok);
    return (
      <ValueCard
        name={`Typed into ${page}`}
        state="applied"
        kind="web"
        Icon={Globe}
        title={page}
        about={`${valuesCopy(typed.length - missed.length)} typed in`}
        action={<ShowPage />}
        note={
          <>
            {secrets}
            <p>
              Check the page, then press its buttons yourself. Nothing was
              submitted.
            </p>
          </>
        }
      >
        {missed.length > 0 && (
          <ul className="value-list" aria-label="Not typed">
            {missed.map((t) => (
              <li key={t.number} className="value-row" data-kind="missed">
                <X aria-hidden />
                <span className="value-words">
                  <b>{t.label}</b>
                  <small>Not typed: {t.problem}</small>
                </span>
              </li>
            ))}
          </ul>
        )}
      </ValueCard>
    );
  }
  if (draft.status === "dismissed")
    return (
      <p className="edit-note" data-state="dismissed">
        <span>Discarded the drafted values for {page}.</span>
        <button
          type="button"
          disabled={busy}
          onClick={() => act(`/browser/drafts/${draft.id}/restore`)}
        >
          Bring back
        </button>
      </p>
    );
  return (
    <ValueCard
      name={`Review values for ${page}`}
      state="pending"
      kind="web"
      Icon={Globe}
      title={page}
      about={`${valuesCopy(draft.fields.length)} to review`}
      marked={
        draft.fields.filter((f) => f.check && row(f).value === f.value).length
      }
      action={<ShowPage />}
      note={
        <>
          {secrets}
          <p>
            Aether types only what you keep, and you press the page's buttons
            yourself.
          </p>
        </>
      }
      foot={
        <>
          <Button
            variant="ghost"
            disabled={busy}
            onClick={() => act(`/browser/drafts/${draft.id}/dismiss`)}
          >
            Discard
          </Button>
          <Button
            disabled={busy || kept.length === 0}
            onClick={() => {
              revealBrowser(); // Watch the values go in, beside the chat.
              void act(`/browser/drafts/${draft.id}/type`, {
                values: kept.map((f) => ({
                  number: f.number,
                  value: row(f).value,
                })),
              });
            }}
          >
            Type into page
          </Button>
        </>
      }
    >
      <Values
        verb="Type"
        row={(id) => row(field.get(id)!)}
        set={(id, change) => set(field.get(id)!, change)}
        onLeave={send}
        values={draft.fields.map((f): Value => ({
          id: String(f.number),
          label: f.label,
          place: f.section,
          source: f.source,
          check: f.check,
          drafted: f.value,
          kind:
            f.kind === "checkbox"
              ? boxKind(f.value)
              : f.kind === "select" || f.kind === "radio"
                ? "choice"
                : "text",
          choices: (f.options ?? [])
            .map((option, index) => f.option_labels?.[index] || option)
            .filter(Boolean)
            .map((label) => ({ value: label, label })),
          longest: f.max_length,
        }))}
      />
    </ValueCard>
  );
}
