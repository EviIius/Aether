import { useCallback, useEffect, useRef, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { api } from "@/lib/api";

/** A value on a review card as it is now: whether it's ticked, and what it says. */
export type Row = { keep: boolean; value: string };
type Field = { value: string; mine?: string | null; keep?: boolean };
type Draft<F> = { id: string; fields: F[] };

/** The two cards: under which name react-query has them, what tells their fields apart, and
 * where the Mac takes changes. */
const CARDS = {
  "form-drafts": { by: "name", url: "/forms/drafts/" },
  "page-drafts": { by: "number", url: "/browser/drafts/" },
} as const;
type Card = keyof typeof CARDS;
const PAUSE = 600; // After the last key, in milliseconds.

/** The rows of a review card: what the model drafted, with what the user has made of it.
 * Changes are kept on the Mac as they're made, so they're still there after a look at another
 * chat, on another device, and for a later answer that goes on from this card. */
export function useCardRows<F extends Field>(
  draft: Draft<F>,
  card: Card,
  messageId: string,
  /** On /design there's no Mac to keep them. */
  preview = false,
) {
  const query = useQueryClient();
  const { by, url } = CARDS[card];
  const key = (field: F) =>
    (field as F & Record<typeof by, string | number>)[by];
  const [changed, setChanged] = useState(new Map<string | number, Row>());
  const unsent = useRef(new Map<string | number, Row>());
  const timer = useRef(0);
  const last = useRef<Promise<unknown>>(Promise.resolve());

  const row = (field: F): Row =>
    changed.get(key(field)) ?? {
      keep: field.keep ?? true,
      value: field.mine ?? field.value,
    };

  const send = useCallback(() => {
    clearTimeout(timer.current);
    const rows = unsent.current;
    if (!rows.size || preview) return;
    unsent.current = new Map();
    // What the card shows when it's opened again before the Mac has answered.
    query.setQueryData<Draft<F>[]>([card, messageId], (drafts) =>
      drafts?.map((one) =>
        one.id === draft.id
          ? {
              ...one,
              fields: one.fields.map((field) => {
                const mine = rows.get(key(field));
                return mine
                  ? { ...field, mine: mine.value, keep: mine.keep }
                  : field;
              }),
            }
          : one,
      ),
    );
    // One after the other: the newest change has to arrive last.
    last.current = last.current
      .then(() =>
        api(
          url + draft.id,
          { rows: [...rows].map(([name, one]) => ({ [by]: name, ...one })) },
          "PATCH",
        ),
      )
      .catch(() => {
        // They go along with the next change.
        for (const [name, one] of rows)
          if (!unsent.current.has(name)) unsent.current.set(name, one);
      });
    // eslint-disable-next-line react-hooks/exhaustive-deps -- `key` is made of `by`.
  }, [query, card, messageId, draft.id, by, url, preview]);
  // Whoever leaves the chat takes nothing with them that isn't kept.
  useEffect(() => send, [send]);

  const set = (field: F, change: Partial<Row>) => {
    const next = { ...row(field), ...change };
    setChanged((rows) => new Map(rows).set(key(field), next));
    unsent.current.set(key(field), next);
    clearTimeout(timer.current);
    timer.current = window.setTimeout(send, PAUSE);
  };
  return { row, set, send };
}

/** What a card's buttons do. The card shows what came of it at once. */
export function useCard(card: Card, messageId: string) {
  const query = useQueryClient();
  const [busy, setBusy] = useState(false);
  const act = async (url: string, body: unknown = {}) => {
    setBusy(true);
    try {
      const after = await api<{ id: string }>(url, body);
      query.setQueryData<{ id: string }[]>([card, messageId], (drafts) =>
        drafts?.map((one) => (one.id === after.id ? after : one)),
      );
    } catch (error) {
      toast.error(
        error instanceof Error && error.message
          ? error.message
          : "Something went wrong. Try again.",
      );
      void query.invalidateQueries({ queryKey: [card, messageId] });
    } finally {
      setBusy(false);
      void query.invalidateQueries({ queryKey: ["inbox"] });
    }
  };
  return { busy, act };
}
