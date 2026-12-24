import type { components } from "./api-types";
export type Chat = components["schemas"]["Chat"];
// The additive discriminator is optional for pre-migration/optimistic text rows.
export type Message = Omit<components["schemas"]["Message"], "kind"> & {
  kind?: components["schemas"]["Message"]["kind"];
};
export type Model = components["schemas"]["ModelInfo"];
export type Attachment = components["schemas"]["Attachment"];
export type Detail = Omit<components["schemas"]["ChatDetail"], "messages"> & {
  messages: Message[];
};
export type RunResponse = Omit<
  components["schemas"]["RunResponse"],
  "user_message" | "assistant_message"
> & { user_message?: Message | null; assistant_message: Message };
export type Bootstrap = components["schemas"]["Bootstrap"];
export type Source = components["schemas"]["Source"];
export type WebRead = components["schemas"]["WebRead"];
export type Params = components["schemas"]["Parameters"];
export class ApiError extends Error {
  constructor(
    public code: string,
    message: string,
  ) {
    super(message);
  }
}
/** What a browser still sends of a page that's gone. */
const LASTS = 60_000;
export async function api<T>(
  url: string,
  body?: unknown,
  method?: string,
  /** It should get there even if the page is closed meanwhile. */
  { surely = false } = {},
): Promise<T> {
  const sent =
    body === undefined || body instanceof FormData
      ? body
      : JSON.stringify(body);
  const response = await fetch("/api" + url, {
    method: method ?? (body === undefined ? "GET" : "POST"),
    headers:
      body instanceof FormData
        ? undefined
        : { "Content-Type": "application/json" },
    body: sent,
    keepalive:
      surely && typeof sent === "string" && new Blob([sent]).size < LASTS,
  });
  if (!response.ok) {
    const data = await response
      .json()
      .catch(() => ({ error: { message: "Connection unavailable" } }));
    throw new ApiError(
      data.error?.code ?? "http_error",
      data.error?.message ?? "Request failed",
    );
  }
  return response.status === 204
    ? (undefined as T)
    : (response.json() as Promise<T>);
}
export type Transcript = components["schemas"]["Transcript"];
export type TranscriptionStatus = components["schemas"]["TranscriptionStatus"];
export type TranscriptionEvent = components["schemas"]["TranscriptionEvent"];

export type Preset = components["schemas"]["Preset"];

export type Folder = components["schemas"]["Folder"];
export type AgentStep = components["schemas"]["AgentStep"];
export type AgentInfo = components["schemas"]["AgentInfo"];
export type AgentThought = components["schemas"]["AgentThought"];
export type ActivityItem = components["schemas"]["ActivityItem"];
export type ActivityPage = components["schemas"]["ActivityPage"];
export type BackupStatus = components["schemas"]["BackupStatus"];
export type MemoryItem = components["schemas"]["Memory"];
export type FormDraft = components["schemas"]["FormDraft"];
export type FormDraftField = components["schemas"]["FormDraftField"];
export type PageDraft = components["schemas"]["PageDraft"];
export type PageDraftField = components["schemas"]["PageDraftField"];
export type PageView = components["schemas"]["PageView"];
export type PageAction = components["schemas"]["PageAction"];
export type BrowserState = components["schemas"]["BrowserState"];
export type FileInfo = components["schemas"]["FileInfo"];
export type BrowserInput = components["schemas"]["BrowserInput"];
export type BrowserFocus = components["schemas"]["BrowserFocus"];
export type BrowserSite = components["schemas"]["BrowserSite"];
export type MeetingNote = components["schemas"]["MeetingNote"];
export type Inbox = components["schemas"]["Inbox"];
export type InboxItem = components["schemas"]["InboxItem"];
export type RecordingRef = components["schemas"]["RecordingRef"];
