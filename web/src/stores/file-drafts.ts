import { create } from "zustand";

/** The changes left out of each draft (unticked): the card under the answer and the reader
 * beside it show the same ones. */
export const useLeftOut = create<Record<string, number[]>>(() => ({}));

const NONE: number[] = [];
export const leftOut = (draft: string) => (state: Record<string, number[]>) =>
  state[draft] ?? NONE;

export function keepChange(draft: string, change: number, keep: boolean) {
  const rest = leftOut(draft)(useLeftOut.getState()).filter(
    (id) => id !== change,
  );
  useLeftOut.setState({ [draft]: keep ? rest : [...rest, change] });
}

export const leaveOut = (draft: string, changes: number[]) =>
  useLeftOut.setState({ [draft]: changes });
