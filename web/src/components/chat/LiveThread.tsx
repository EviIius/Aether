import type { ImageIteration } from "./ImageActions";
import type { ImageJob } from "@/lib/image-events";
import { WorkingLine } from "./WorkingLine";
import { Thinking } from "./Thinking";
import { workingPhase } from "@/lib/status-words";
import { useFreshRows } from "@/stores/fresh";
import { useReducedMotion } from "@/hooks/useReducedMotion";
import type { AttachmentLocal } from "@/hooks/useUploads";
import type { AttachmentTray } from "./AttachmentTray";
import {
  lazy,
  memo,
  Profiler,
  useMemo,
  type Dispatch,
  type SetStateAction,
  Suspense,
  useContext,
  useEffect,
  useRef,
  useState,
  type RefObject,
} from "react";
import { AlarmClock, TriangleAlert } from "lucide-react";
import { RoutineRuns } from "@/lib/routines";
import { modelLabel, replyState } from "@/lib/chat-presentation";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import type { Message, Source, WebRead, Model, Bootstrap } from "@/lib/api";
import { MessageActions } from "./MessageActions";
import { OtherModels } from "./MoreActions";
import { AnswerFiles } from "./AnswerFiles";
import { RecordingReference } from "./RecordingReference";
import { StatsLine } from "./StatsLine";
import { SearchActivity } from "./SearchActivity";
import { messageError } from "@/lib/errors";
import { SourcesSheet } from "./SourcesSheet";
import MessageAttachments from "./MessageAttachments";
import { Loading } from "@/components/ui/loading";
const Markdown = lazy(() => import("./Markdown"));
const ImageTurn = lazy(() => import("./ImageTurn"));
const ImagePrompt = lazy(() => import("./ImagePrompt"));
function Attachments({
  message,
  local,
  model,
  fixtures,
}: {
  message: Message;
  local?: Record<string, AttachmentLocal>;
  model?: Model;
  fixtures?: React.ComponentProps<typeof AttachmentTray>["fixtures"];
}) {
  if (!message.attachments?.length) return null;
  return (
    <MessageAttachments
      attachments={message.attachments}
      local={local}
      model={model}
      fixtures={fixtures}
    />
  );
}
type LiveThreadProps = {
  imagePreview?: boolean;
  attachmentLocal?: Record<string, AttachmentLocal>;
  attachmentFixtures?: React.ComponentProps<typeof AttachmentTray>["fixtures"];
  onImageIteration?: ImageIteration;
  onImageAction?: (message: Message, action: "retry" | "cancel") => void;
  pending?: Message | null;
  position?: number;
  onScrollChange?: (scrolled: boolean) => void;
  onRegenerateWith?: (message: Message, model: Model) => void;
  models?: Model[];
  selectedModel?: Model;
  connections?: Bootstrap["connections"];
  onSettings?: (pane?: string) => void;
  onChatSettings?: () => void;
  onNew?: () => void;
  onContinue?: (message: Message) => void;
  continueBlocked?: boolean;
  messages: Message[];
  all: Message[];
  stage?: string;
  steps?: { label: string; detail: string; status: string }[];
  scrollRef: RefObject<HTMLDivElement | null>;
  onAboveBottomChange: (above: boolean) => void;
  onRegenerate: (message: Message, force?: boolean) => void;
  onStop?: () => void;
  onAnswerNow?: () => void;
  onEdit: (message: Message, text: string) => Promise<boolean>;
  onBranch: (id: string) => void;
  sources?: Record<string, Source[]>;
  reads?: Record<string, WebRead[]>;
  renderSources?: (
    message: Message,
    sources: Source[],
    reads: WebRead[],
  ) => React.ReactNode;
};
export function LiveThread({
  messages,
  all,
  onImageAction,
  onImageIteration,
  stage,
  steps,
  scrollRef,
  onAboveBottomChange,
  onRegenerate,
  onStop,
  onAnswerNow,
  onEdit,
  onBranch,
  sources,
  reads,
  renderSources,
  selectedModel,
  models = [],
  connections = [],
  onSettings,
  onChatSettings,
  onNew,
  onContinue,
  continueBlocked,
  onRegenerateWith,
  pending,
  position,
  onScrollChange,
  attachmentLocal,
  attachmentFixtures,
  imagePreview,
}: LiveThreadProps) {
  const [editing, setEditing] = useState<string | null>(null),
    [draft, setDraft] = useState("");
  const stick = useRef(true);
  const handlers = useRef({
    onStop,
    onAnswerNow,
    onImageAction,
    onImageIteration,
    onRegenerate,
    onEdit,
    onBranch,
    onSettings,
    onChatSettings,
    onNew,
    onContinue,
    onRegenerateWith,
    renderSources,
  });
  useEffect(() => {
    handlers.current = {
      onStop,
      onAnswerNow,
      onImageAction,
      onImageIteration,
      onRegenerate,
      onEdit,
      onBranch,
      onSettings,
      onChatSettings,
      onNew,
      onContinue,
      onRegenerateWith,
      renderSources,
    };
  });
  const stable = useMemo(
    () => ({
      onStop: () => handlers.current.onStop?.(),
      onAnswerNow: () => handlers.current.onAnswerNow?.(),
      onImageIteration: ((...args) =>
        handlers.current.onImageIteration?.(...args)) as ImageIteration,
      onImageAction: (message: Message, action: "retry" | "cancel") =>
        handlers.current.onImageAction?.(message, action),
      onRegenerate: (message: Message, force?: boolean) =>
        handlers.current.onRegenerate(message, force),
      onEdit: (message: Message, text: string) =>
        handlers.current.onEdit(message, text),
      onBranch: (id: string) => handlers.current.onBranch(id),
      onSettings: (pane?: string) => handlers.current.onSettings?.(pane),
      onChatSettings: () => handlers.current.onChatSettings?.(),
      onNew: () => handlers.current.onNew?.(),
      onContinue: (message: Message) => handlers.current.onContinue?.(message),
      onRegenerateWith: (message: Message, model: Model) =>
        handlers.current.onRegenerateWith?.(message, model),
    }),
    [],
  );
  const threadImages = useMemo(
    () =>
      messages.flatMap((row) =>
        row.role === "assistant" ? (row.images ?? []) : [],
      ),
    [messages],
  );
  const mixedModels =
    new Set(
      messages
        .filter((row) => row.role === "assistant" && row.model)
        .map((row) => row.model!.connection_id + row.model!.model_id),
    ).size > 1;
  const [announcement, setAnnouncement] = useState("");
  const last = [...messages]
    .reverse()
    .find((message) => message.role === "assistant");
  const previous = useRef<{ id: string; status: string } | null>(null);
  useEffect(() => {
    let text = "";
    if (
      last?.status === "streaming" &&
      (previous.current?.id !== last.id ||
        previous.current.status !== "streaming")
    )
      text = "Generating response";
    else if (
      last &&
      previous.current?.id === last.id &&
      previous.current.status === "streaming" &&
      last.status !== "streaming"
    )
      text =
        last.status === "error" || last.status === "interrupted"
          ? `Response failed: ${last.error?.message ?? "An error occurred"}`
          : last.status === "stopped"
            ? "Response stopped"
            : "Response complete";
    previous.current = last ? { id: last.id, status: last.status } : null;
    if (!text) return;
    setAnnouncement("");
    const frame = requestAnimationFrame(() => setAnnouncement(text));
    return () => cancelAnimationFrame(frame);
  }, [last?.id, last?.status, last?.error?.message]);
  useEffect(() => {
    const listener = () => {
      const last = [...messages]
        .reverse()
        .find((m) => m.role === "user" && m.kind !== "image");
      if (last) {
        setEditing(last.id);
        setDraft(last.content);
      }
    };
    window.addEventListener("workbench:edit-last", listener);
    return () => window.removeEventListener("workbench:edit-last", listener);
  }, [messages]);
  useEffect(() => {
    if (stick.current && scrollRef.current)
      scrollRef.current.scrollTop = scrollRef.current.scrollHeight;
  }, [messages, steps, pending, scrollRef]);
  // The models an answer can be tried again with, read when its menu opens.
  const otherModels = useRef(models);
  useEffect(() => {
    otherModels.current = models;
  }, [models]);
  return (
    <OtherModels.Provider value={otherModels}>
      <p className="sr-only" role="status">
        {announcement}
      </p>
      <div
        ref={scrollRef}
        className="thread-scroll"
        data-testid="thread"
        role="log"
        aria-live="off"
        aria-label="Conversation"
        onScroll={() => {
          const e = scrollRef.current;
          if (e) {
            stick.current = e.scrollHeight - e.clientHeight - e.scrollTop < 80;
            onAboveBottomChange(!stick.current);
            onScrollChange?.(e.scrollTop > 0);
          }
        }}
      >
        <div className="thread-column">
          {messages.map((message) => (
            <MessageRow
              key={message.id}
              message={message}
              lastAssistant={last?.id === message.id}
              showModel={mixedModels}
              // What only some rows need goes only to those: a model loading or an answer
              // starting must not draw a long chat again.
              continueBlocked={
                replyState(message) ? continueBlocked : undefined
              }
              replyImages={
                message.role === "user" && message.kind === "image"
                  ? (messages.find(
                      (row) =>
                        row.role === "assistant" &&
                        row.parent_id === message.id,
                    )?.images ?? undefined)
                  : undefined
              }
              all={all}
              threadImages={message.kind === "image" ? threadImages : undefined}
              position={message.status === "streaming" ? position : undefined}
              stage={message.status === "streaming" ? stage : undefined}
              steps={message.status === "streaming" ? steps : undefined}
              sources={sources?.[message.id]}
              reads={reads?.[message.id]}
              renderSources={renderSources}
              selectedModel={
                message.attachments?.length || message.kind === "image"
                  ? selectedModel
                  : undefined
              }
              models={message.error ? models : undefined}
              connections={message.error ? connections : undefined}
              attachmentLocal={
                message.attachments?.length ? attachmentLocal : undefined
              }
              attachmentFixtures={attachmentFixtures}
              imagePreview={imagePreview}
              {...stable}
              editing={editing === message.id ? editing : null}
              draft={editing === message.id ? draft : ""}
              setEditing={setEditing}
              setDraft={setDraft}
            />
          ))}
          {pending && (
            <OptimisticRow
              message={pending}
              local={attachmentLocal}
              model={selectedModel}
              fixtures={attachmentFixtures}
            />
          )}
        </div>
      </div>
    </OtherModels.Provider>
  );
}

function useFreshRow(id: string) {
  const fresh = useFreshRows((state) => Boolean(state.ids[id]));
  const reduced = useReducedMotion();
  useEffect(() => {
    if (!fresh) return;
    if (reduced) {
      useFreshRows.getState().clear(id);
      return;
    }
    const timeout = setTimeout(() => useFreshRows.getState().clear(id), 400);
    return () => clearTimeout(timeout);
  }, [fresh, reduced, id]);
  return fresh;
}
function OptimisticRow({
  message,
  local,
  model,
  fixtures,
}: {
  message: Message;
  local?: Record<string, AttachmentLocal>;
  model?: Model;
  fixtures?: React.ComponentProps<typeof AttachmentTray>["fixtures"];
}) {
  const fresh = useFreshRow(message.id);
  return (
    <div data-testid="optimistic-send">
      <article
        aria-label="user message"
        data-message-id={message.id}
        id={`m-${message.id}`}
        data-fresh={fresh || undefined}
        onAnimationEnd={(event) => {
          if (event.target === event.currentTarget)
            useFreshRows.getState().clear(message.id);
        }}
        className="message-row message-row-user min-w-0"
      >
        <h2 className="sr-only">You said</h2>
        <Attachments
          message={message}
          local={local}
          model={model}
          fixtures={fixtures}
        />
        <div className="user-bubble ml-auto w-fit">
          <p className="whitespace-pre-wrap break-words">{message.content}</p>
        </div>
      </article>
      <WorkingLine
        id={message.id}
        began={Date.parse(message.created_at)}
        phase={{ kind: "working", label: "Working", announcement: "Working" }}
      />
    </div>
  );
}

type MessageRowProps = Omit<
  LiveThreadProps,
  "messages" | "scrollRef" | "onAboveBottomChange" | "sources" | "reads"
> & {
  message: Message;
  threadImages?: ImageJob[];
  replyImages?: ImageJob[];
  lastAssistant?: boolean;
  /** Name the model above the answer: for chats where more than one has answered. */
  showModel?: boolean;
  sources?: Source[];
  reads?: WebRead[];
  editing: string | null;
  draft: string;
  setEditing: Dispatch<SetStateAction<string | null>>;
  setDraft: Dispatch<SetStateAction<string>>;
};
export const MessageRow = memo(function MessageRow({
  message,
  threadImages,
  onImageIteration,
  lastAssistant = true,
  showModel = false,
  position,
  all,
  stage,
  steps,
  onRegenerate,
  onStop,
  onAnswerNow,
  onEdit,
  onBranch,
  sources,
  reads,
  renderSources,
  selectedModel,
  models = [],
  connections = [],
  onSettings,
  onChatSettings,
  onNew,
  onContinue,
  continueBlocked,
  replyImages,
  onRegenerateWith,
  onImageAction,
  editing,
  draft,
  setEditing,
  setDraft,
  attachmentLocal,
  attachmentFixtures,
  imagePreview,
}: MessageRowProps) {
  const fresh = useFreshRow(message.id);
  const routineRun = useContext(RoutineRuns).has(message.id);
  const content = (
    <article
      aria-label={`${message.role} message`}
      className={`message-row min-w-0 ${message.role === "user" ? "message-row-user" : ""}`}
      data-fresh={fresh || undefined}
      onAnimationEnd={(event) => {
        if (event.target === event.currentTarget)
          useFreshRows.getState().clear(message.id);
      }}
      data-message-id={message.id}
      id={`m-${message.id}`}
      style={
        message.status !== "streaming" && message.role !== "user"
          ? { contentVisibility: "auto", containIntrinsicSize: "auto 180px" }
          : undefined
      }
      aria-busy={message.status === "streaming"}
    >
      <h2 className="sr-only">
        {message.role === "user"
          ? routineRun
            ? "Your routine asked"
            : "You said"
          : `${message.model?.model_id ?? "Assistant"} replied`}
      </h2>
      {message.role === "user" ? (
        editing === message.id ? (
          <div>
            {!!message.attachments?.length && (
              <p className="mb-3 text-xs text-fg-2">
                Attachments aren't carried over when you edit. Ask a follow-up
                instead.
              </p>
            )}
            <Textarea
              aria-label="Edit message"
              value={draft}
              onChange={(e) => setDraft(e.target.value)}
            />
            <div className="mt-2 flex gap-2">
              <Button variant="outline" onClick={() => setEditing(null)}>
                Cancel
              </Button>
              <Button
                disabled={!draft.trim()}
                onClick={async () => {
                  if (await onEdit(message, draft)) setEditing(null);
                }}
              >
                Send
              </Button>
            </div>
          </div>
        ) : (
          <>
            <Attachments
              message={message}
              local={attachmentLocal}
              model={selectedModel}
              fixtures={attachmentFixtures}
            />
            <RecordingReference message={message} />
            {routineRun && (
              <p
                data-slot="routine-run"
                className="mb-1 flex items-center justify-end gap-1 text-xs text-fg-3"
              >
                <AlarmClock aria-hidden className="size-3.5" />
                Routine
              </p>
            )}
            <div className="user-bubble ml-auto w-fit">
              {message.kind === "image" && (
                <Suspense
                  fallback={<p className="text-xs text-fg-2">Image request</p>}
                >
                  <ImagePrompt
                    key={replyImages?.[0]?.id}
                    jobs={replyImages ?? []}
                    preview={imagePreview}
                  />
                </Suspense>
              )}
              <p className="whitespace-pre-wrap break-words">
                {message.content}
              </p>
            </div>
          </>
        )
      ) : message.kind === "image" ? (
        <Suspense
          fallback={<Loading label="Loading images…" rows={1} height="h-48" />}
        >
          <ImageTurn
            preview={imagePreview}
            message={message}
            all={all}
            onBranch={onBranch}
            onAction={onImageAction}
            threadImages={threadImages}
            onIteration={onImageIteration}
            vision={selectedModel?.vision === true}
          />
        </Suspense>
      ) : (
        <>
          {message.stats?.dropped_message_count ? (
            <p className="mb-4 border-b border-line pb-3 text-xs text-fg-3">
              Earlier messages are outside the model's context window
            </p>
          ) : null}
          {showModel && message.model && (
            <p className="answer-model">{modelLabel(message.model)}</p>
          )}
          {!message.reasoning && (
            <WorkingLine
              id={message.id}
              began={Date.parse(message.created_at)}
              phase={workingPhase(message, stage, steps, position)}
            />
          )}
          <SearchActivity
            message={message}
            sources={sources ?? []}
            steps={message.status === "streaming" ? steps : undefined}
            onRetry={() => onRegenerate(message, true)}
            onAnswerNow={
              message.status === "streaming" ? onAnswerNow : undefined
            }
          />
          {message.reasoning && (
            <Thinking
              id={message.id}
              phase={workingPhase(message, stage, steps, position) ?? undefined}
              text={message.reasoning}
              duration={message.stats?.reasoning_ms}
              live={message.status === "streaming" && !message.content}
              startedAt={
                message.stats?.ttft_ms != null
                  ? Date.parse(message.created_at) + message.stats.ttft_ms
                  : undefined
              }
              onStop={onStop}
            />
          )}
          <Suspense
            fallback={
              <div
                role="status"
                aria-label="Loading formatted answer"
                className="space-y-3 py-3"
              >
                <div className="skeleton h-4 w-4/5" />
                <div className="skeleton h-4 w-3/5" />
              </div>
            }
          >
            <Markdown
              text={message.content}
              sources={sources}
              streaming={message.status === "streaming"}
            />
          </Suspense>
          {message.error && (
            <div
              role="alert"
              className="mt-4 rounded-lg border border-line p-4"
            >
              <p className="flex items-start gap-2 text-sm text-danger">
                <TriangleAlert className="size-4 shrink-0" />
                {messageError(message, models, connections)}
              </p>
              <div className="mt-3 flex flex-wrap gap-2">
                {message.error.code !== "context_overflow" &&
                  message.error.code !== "model_not_found" && (
                    <Button
                      variant="outline"
                      onClick={() => onRegenerate(message)}
                    >
                      Retry
                    </Button>
                  )}
                {message.error.code === "runtime_unreachable" && (
                  <Button
                    variant="outline"
                    onClick={() => onSettings?.("Connections")}
                  >
                    Open settings
                  </Button>
                )}
                {message.error.code === "model_not_found" && (
                  <Button
                    variant="outline"
                    onClick={() => onSettings?.("Models")}
                  >
                    Choose model
                  </Button>
                )}
                {message.error.code === "model_load_failed" && (
                  <Button
                    variant="outline"
                    onClick={() => onSettings?.("Models")}
                  >
                    Models
                  </Button>
                )}
                {message.error.code === "context_overflow" && (
                  <>
                    <Button variant="outline" onClick={onNew}>
                      Start new chat
                    </Button>
                    <Button variant="outline" onClick={onChatSettings}>
                      Chat controls
                    </Button>
                  </>
                )}
              </div>
            </div>
          )}
          {!renderSources &&
            (message.web?.status === "used" ||
              message.library?.status === "used") && (
              <>
                <SourcesSheet
                  message={message}
                  sources={sources ?? []}
                  reads={reads ?? []}
                />
                {message.web?.notice?.code === "uncited" && (
                  <p className="mb-3 text-xs text-fg-3">
                    This answer doesn't cite specific sources.
                  </p>
                )}
              </>
            )}
          {renderSources?.(message, sources ?? [], reads ?? [])}
          <AnswerFiles message={message} />
          {replyState(message) && (
            <div
              className="mt-3 flex flex-wrap items-center gap-1 text-sm text-fg-2"
              data-slot="reply-outcome"
            >
              <span role="status">{replyState(message)}</span>
              {message.status === "stopped" &&
                message.content.trim() &&
                onContinue && (
                  <Button
                    variant="ghost"
                    disabled={continueBlocked}
                    onClick={() => onContinue(message)}
                  >
                    Continue
                  </Button>
                )}
              <Button
                variant="ghost"
                disabled={continueBlocked}
                onClick={() => onRegenerate(message)}
              >
                Retry
              </Button>
            </div>
          )}
        </>
      )}
      {message.status !== "streaming" &&
        (message.kind !== "image" || message.role === "user") && (
          <div
            data-slot="message-footer"
            data-role={message.role}
            data-last={lastAssistant || undefined}
            className="flex flex-wrap items-center justify-between gap-x-3"
          >
            <div data-slot="message-actions">
              <MessageActions
                message={message}
                onRegenerateWith={(m) => onRegenerateWith?.(message, m)}
                messages={all}
                onEdit={() => {
                  setEditing(message.id);
                  setDraft(message.content);
                }}
                onRegenerate={() => onRegenerate(message)}
                onBranch={onBranch}
                hideRegenerate={!!replyState(message)}
              />
            </div>
            {message.role === "assistant" && (
              <div data-slot="message-stats" className="min-w-0 text-right">
                <StatsLine message={message} />
              </div>
            )}
          </div>
        )}
    </article>
  );
  return import.meta.env.DEV ? (
    <Profiler
      id={message.id}
      onRender={(id, phase, actualDuration) =>
        window.dispatchEvent(
          new CustomEvent("workbench:message-render", {
            detail: { id, phase, actualDuration },
          }),
        )
      }
    >
      {content}
    </Profiler>
  ) : (
    content
  );
});
