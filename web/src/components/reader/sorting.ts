/** Where something goes in a list that's pulled over it, in one column or in rows. */

/** Where one of them is in the list. */
export type Slot = { x: number; y: number; w: number; h: number };

const middle = ({ x, y, w, h }: Slot) => [x + w / 2, y + h / 2] as const;

/** Whether one comes before a point, as they're read: it's in a row over it, or left of it. */
function isBefore(
  slot: Slot,
  [x, y]: readonly [number, number],
  column: boolean,
) {
  const [across, down] = middle(slot);
  if (column) return down < y;
  return slot.y + slot.h < y || (slot.y <= y && across < x);
}

const isColumn = (slots: Slot[]) =>
  slots.every(({ x }) => Math.abs(x - slots[0]!.x) < 1);

/** Which place one has among all, once it's been pulled by so much. */
export function placeAt(
  slots: Slot[],
  from: number,
  [right, down]: readonly [number, number],
) {
  const [x, y] = middle(slots[from]!);
  const point = [x + right, y + down] as const;
  const column = isColumn(slots);
  return slots.filter(
    (slot, at) => at !== from && isBefore(slot, point, column),
  ).length;
}

/** The line between those that it would come between, or none where it is already. */
export function seamAt(
  slots: Slot[],
  from: number,
  to: number,
  [, down]: readonly [number, number],
): Slot | null {
  if (to === from) return null;
  const others = slots.filter((_, at) => at !== from);
  const [before, after] = [others[to - 1], others[to]];
  const gap = gapOf(slots);
  if (isColumn(slots)) {
    const y = after ? after.y - gap / 2 : before!.y + before!.h + gap / 2;
    return { x: slots[0]!.x, y, w: slots[0]!.w, h: 0 };
  }
  // At the end of a row, or the beginning of the next one: where it's held.
  const [, y] = middle(slots[from]!);
  const inRow = (slot?: Slot) =>
    !!slot && slot.y <= y + down && y + down <= slot.y + slot.h;
  const beside = after && (inRow(after) || !inRow(before)) ? after : before!;
  const x =
    beside === after ? beside.x - gap / 2 : beside.x + beside.w + gap / 2;
  return { x, y: beside.y, w: 0, h: beside.h };
}

/** How far they are apart. */
function gapOf([one, next]: Slot[]) {
  if (!one || !next) return 0;
  return next.y > one.y ? next.y - one.y - one.h : next.x - one.x - one.w;
}
