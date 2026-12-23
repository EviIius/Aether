import type { InboxItem } from "./api";
import { agoLabel } from "./watches";

/** Waiting for you: the words for each kind of item, kept apart from the UI so they're
 * the same on Home, in the sidebar and in tests. */

export const itemKey = (item: InboxItem) => `${item.kind}:${item.id}`;

const plural = (n: number, one: string, many = one + "s") =>
  `${n.toLocaleString()} ${n === 1 ? one : many}`;

/** "3 things are waiting for you", for screen readers and the sidebar's label. */
export function waitingLabel(count: number): string {
  return count === 1
    ? "1 thing is waiting for you"
    : `${count.toLocaleString()} things are waiting for you`;
}

/** Where an item's chat opens: at the answer it came from, when there is one. */
export function itemPath(item: InboxItem): string | null {
  if (!item.chat_id) return null;
  return item.message_id
    ? `/c/${item.chat_id}#m-${item.message_id}`
    : `/c/${item.chat_id}`;
}

export function itemCopy(
  item: InboxItem,
  now = new Date(),
): {
  kind: string;
  title: string;
  detail: string;
} {
  const from = item.chat_title ? ` · ${item.chat_title}` : "";
  if (item.kind === "memory")
    return {
      kind: "Save to your memory?",
      title: `“${item.text}”`,
      detail: "Suggested in a chat" + from,
    };
  if (item.kind === "form")
    return {
      kind: "Form values to review",
      title: item.text,
      detail: plural(item.values ?? 0, "value") + " drafted" + from,
    };
  if (item.kind === "edit")
    return {
      kind: "Changes to review",
      title: item.text,
      detail: plural(item.values ?? 0, "change") + " drafted" + from,
    };
  if (item.kind === "watch")
    return {
      kind: item.chat_title || "A watch",
      title: item.text,
      // Seen late, it can be over again.
      detail: [
        "Told you " + agoLabel(item.created_at, now),
        item.now && `Now: ${item.now}`,
      ]
        .filter(Boolean)
        .join(" · "),
    };
  return item.failed
    ? {
        kind: "Meeting notes couldn't be written",
        title: item.text,
        detail: item.failed,
      }
    : {
        kind: "Meeting notes are ready",
        title: item.text,
        detail: "Written from the recording's transcript",
      };
}

/** What a finished action leaves on the row for a moment before it goes. */
export const DONE = {
  save: "Saved to your memory",
  forget: "Not saved",
  discard: "Values discarded",
  drop: "Changes discarded",
  dismiss: "Dismissed",
  filed: "Saved to your Library",
} as const;
