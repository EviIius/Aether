import { create } from "zustand";
import type { FileChange, FileDraft } from "@/lib/file-drafts";

/** The changes left out of each draft (unticked): the card under the answer and the reader
 * beside it show the same ones. */
export const useLeftOut = create<Record<string, number[]>>(() => ({}));

const NONE: number[] = [];
export const leftOut = (draft: string) => (state: Record<string, number[]>) =>
  state[draft] ?? NONE;

/** Ticks a change, or leaves it out. What it can't do without is ticked along, and what can't do
 * without it is left out too: a chart goes with the pivot table it draws. */
export function keepChange(
  draft: string,
  change: number,
  keep: boolean,
  changes: FileChange[] = [],
) {
  const out = new Set(leftOut(draft)(useLeftOut.getState()));
  const turn = (id: number) => {
    if (out.has(id) !== keep && id !== change) return;
    if (keep) out.delete(id);
    else out.add(id);
    for (const other of changes) {
      const along = keep
        ? changes.find((one) => one.id === id)?.needs?.includes(other.id)
        : other.needs?.includes(id);
      if (along && out.has(other.id) === keep) turn(other.id);
    }
  };
  turn(change);
  useLeftOut.setState({ [draft]: [...out] });
}

export const leaveOut = (draft: string, changes: number[]) =>
  useLeftOut.setState({ [draft]: changes });

/** A draft that goes on from an earlier one: what was left out there stays left out. */
export function carryOn(draft: FileDraft) {
  const state = useLeftOut.getState();
  const before = state[draft.goes_on_from ?? ""];
  if (!before?.length || state[draft.id]) return;
  const there = new Set(draft.changes.map((change) => change.id));
  leaveOut(
    draft.id,
    before.filter((id) => there.has(id)),
  );
}
