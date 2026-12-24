import { useCallback, useEffect, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { bringInSight } from "@/lib/scroll-glide";

/** The cards under an answer. They're read while it's written, and again when there's more on
 * one, but come only once it's done, so nothing moves while he reads; with a movement when he
 * watched the answer, and without one in an old chat. */
export function useAnswerCards<T>(
  queryKey: [string, string],
  read: () => Promise<T[]>,
  {
    made,
    live = false,
    preview,
  }: {
    /** How often the answer put something on a card. */
    made: number;
    live?: boolean;
    /** Only for /design: cards instead of asking the server. */
    preview?: T[];
  },
) {
  const state = useQuery({ queryKey, queryFn: read, enabled: !preview });
  const seen = useRef(made);
  const { refetch } = state;
  useEffect(() => {
    if (seen.current === made) return;
    seen.current = made;
    void refetch();
  }, [made, refetch]);
  const [watched, setWatched] = useState(live);
  if (live && !watched) setWatched(true);
  const arrive = useCallback(
    (cards: HTMLElement | null) => {
      if (cards && watched) requestAnimationFrame(() => bringInSight(cards));
    },
    [watched],
  );
  return {
    cards: live ? [] : (preview ?? state.data ?? []),
    /** For the element around the cards. */
    around: {
      ref: arrive,
      className: "edit-cards",
      "data-arrives": watched || undefined,
    },
  };
}
