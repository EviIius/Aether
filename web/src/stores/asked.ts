import { create } from "zustand";

/** A recording that stands in a message box, to be asked about. */
export type AskedRecording = { id: string; name: string; seconds?: number };

const MOST = 5;
const NONE: AskedRecording[] = [];

/** The recordings each message box asks about, by whose draft it is (lib/draft owner). */
const useAsked = create<{ boxes: Record<string, AskedRecording[]> }>(() => ({
  boxes: {},
}));

const change = (
  box: string,
  how: (now: AskedRecording[]) => AskedRecording[],
) =>
  useAsked.setState(({ boxes }) => ({
    boxes: { ...boxes, [box]: how(boxes[box] ?? NONE) },
  }));

export const asked = {
  of: (box: string) => useAsked.getState().boxes[box] ?? NONE,
  /** Adds one; false when there's no room for another. */
  add(box: string, recording: AskedRecording) {
    const now = asked.of(box);
    if (now.some((one) => one.id === recording.id)) return true;
    if (now.length >= MOST) return false;
    change(box, (all) => [...all, recording]);
    return true;
  },
  remove: (box: string, id: string) =>
    change(box, (all) => all.filter((one) => one.id !== id)),
  clear: (box: string) => change(box, () => NONE),
};

export const useAskedRecordings = (box?: string) =>
  useAsked((state) => (box ? (state.boxes[box] ?? NONE) : NONE));
