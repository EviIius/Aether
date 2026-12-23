const KEPT = "aether-drafts";
/** The unsent words that a page kept when it loaded itself again (lib/pwa.ts). */
function kept(): [string, string][] {
  try {
    const value = sessionStorage.getItem(KEPT);
    sessionStorage.removeItem(KEPT);
    return value ? (JSON.parse(value) as [string, string][]) : [];
  } catch {
    return [];
  }
}
export const drafts = new Map<string, string>(kept());
export const imageDrafts = new Map<string, string>();
export function keepDrafts() {
  const unsent = [...drafts].filter(([, text]) => text.trim());
  if (!unsent.length) return;
  try {
    sessionStorage.setItem(KEPT, JSON.stringify(unsent));
  } catch {
    // Without storage they can't be kept.
  }
}

/** Whose unsent message it is: a chat's, or that of the next new chat, which every project
 * has for itself. */
export const draftOwner = (chatId?: string, projectId?: string) =>
  chatId ?? (projectId ? `new/${projectId}` : "new");
export const isNewChat = (key: string) =>
  key === "new" || key.startsWith("new/");
/** Where a new chat starts, as the server wants to hear it. */
export const startsIn = (key: string) =>
  key.startsWith("new/") ? { folder_id: key.slice(4) } : {};

const listeners = new Map<string, Set<() => void>>();
const owners = new Map<string, object>();
export function subscribeDraft(key: string, listener: () => void) {
  const group = listeners.get(key) ?? new Set<() => void>();
  listeners.set(key, group);
  group.add(listener);
  return () => {
    group.delete(listener);
    if (!group.size) listeners.delete(key);
  };
}
function publishDraft(key: string) {
  for (const listener of listeners.get(key) ?? []) listener();
}
export function writeDraft(key: string, text: string) {
  drafts.set(key, text);
  publishDraft(key);
}
export function editDraft(key: string) {
  // Even an intentional edit back to empty supersedes an in-flight send.
  owners.delete(key);
}
export function beginDraftSend(key: string, text: string, optimistic: boolean) {
  const token = {};
  owners.set(key, token);
  if (optimistic) writeDraft(key, "");
  return { key, text, optimistic, token };
}
export function finishDraftSend(
  send: ReturnType<typeof beginDraftSend>,
  accepted: boolean,
) {
  if (
    owners.get(send.key) !== send.token ||
    drafts.get(send.key) !== (send.optimistic ? "" : send.text)
  )
    return;
  owners.delete(send.key);
  if (accepted) drafts.delete(send.key);
  else drafts.set(send.key, send.text);
  publishDraft(send.key);
}

export type ImageRefinement = {
  job: import("@/lib/image-events").ImageJob;
  position: number;
};
export type ImageComposerCommand = {
  key: string;
  mode: "image" | "chat";
  refinement?: ImageRefinement;
};
export const imageRefinements = new Map<string, ImageRefinement>();
