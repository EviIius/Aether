import type { ImageIteration } from "./ImageActions";
import type { ImageJob } from "@/lib/image-events";
import { AnswerFlow, searchBlocked } from "./AnswerFlow";
import { MessageEditor } from "./MessageEditor";
import { WorkGroup } from "./WorkGroup";
import { useFreshRows } from "@/stores/fresh";
import { useReducedMotion } from "@/hooks/useReducedMotion";
import { useThreadScroll } from "@/hooks/useThreadScroll";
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
import {
  AudioLines,
  BellRing,
  CalendarClock,
  TriangleAlert,
} from "lucide-react";
import { RoutineRuns } from "@/lib/routines";
import { modelLabel, replyState } from "@/lib/chat-presentation";
import { Button } from "@/components/ui/button";
import type { Message, Source, WebRead, Model, Bootstrap } from "@/lib/api";
import type { ResearchChange } from "@/lib/research";
import { openRecording } from "@/lib/files";
import { called, meetingName } from "@/lib/meetings";
import { useSpeech } from "@/lib/speech/player";
import { TOOLS } from "@/lib/tools";
import { saidAt } from "@/lib/watches";
import { Weather } from "@/components/brief/Weather";
import { SpokenMarks } from "@/components/speech/SpokenMarks";
import { dayLabel } from "@/lib/brief";
import { MessageActions } from "./MessageActions";
import { OtherModels } from "./MoreActions";
import { AnswerFiles } from "./AnswerFiles";
import { RecordingReference } from "./RecordingReference";
import { messageError } from "@/lib/errors";
import { SourcesSheet } from "./SourcesSheet";
import MessageAttachments from "./MessageAttachments";
import { Loading } from "@/components/ui/loading";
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
  /** For the arrow button: goes to the end, and along with it from there. */
  endRef?: RefObject<(() => void) | null>;
  onAboveBottomChange: (above: boolean) => void;
  onRegenerate: (message: Message, force?: boolean) => void;
  onStop?: () => void;
  onAnswerNow?: () => void;
  /** Change a research plan that waits, or start it. */
  onPlan?: (change: ResearchChange) => Promise<unknown>;
  onEdit: (message: Message, text: string) => Promise<boolean>;
  onBranch: (id: string) => void;
  sources?: Record<string, Source[]>;
  reads?: Record<string, WebRead[]>;
};
export function LiveThread({
  messages,
  all,
  onImageAction,
  onImageIteration,
  stage,
  steps,
  scrollRef,
  endRef,
  onAboveBottomChange,
  onRegenerate,
  onStop,
  onAnswerNow,
  onPlan,
  onEdit,
  onBranch,
  sources,
  reads,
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
  const column = useRef<HTMLDivElement>(null);
  const scrolled = useThreadScroll({
    view: scrollRef,
    column,
    messages,
    steps,
    pending,
    end: endRef,
    onAboveBottomChange,
    onScrollChange,
  });
  const handlers = useRef({
    onStop,
    onAnswerNow,
    onPlan,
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
  });
  useEffect(() => {
    handlers.current = {
      onStop,
      onAnswerNow,
      onPlan,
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
    };
  });
  const stable = useMemo(
    () => ({
      onStop: () => handlers.current.onStop?.(),
      onAnswerNow: () => handlers.current.onAnswerNow?.(),
      onPlan: async (change: ResearchChange) =>
        handlers.current.onPlan?.(change),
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
  // The models an answer can be tried again with, read when its menu opens.
  const otherModels = useRef(models);
  useEffect(() => {
    otherModels.current = models;
  }, [models]);
  // Said once in a chat, over the first answer it's about.
  const blocked = messages.find(searchBlocked)?.id;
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
        onScroll={scrolled}
      >
        <div ref={column} className="thread-column">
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
              noticed={
                (searchBlocked(message) && message.id !== blocked) || undefined
              }
              all={all}
              threadImages={message.kind === "image" ? threadImages : undefined}
              position={message.status === "streaming" ? position : undefined}
              stage={message.status === "streaming" ? stage : undefined}
              steps={message.status === "streaming" ? steps : undefined}
              sources={sources?.[message.id]}
              reads={reads?.[message.id]}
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
/** What a message was sent with, over its bubble: "Deep research". */
function SentWith({ message }: { message: Message }) {
  const { tool, recordings } = message;
  if (recordings?.length)
    return (
      <p className="sent-with" data-slot="sent-with">
        {recordings.map((one) => (
          <button
            key={one.id}
            type="button"
            className="sent-recording"
            onClick={() =>
              void openRecording(one.id, one.title || called(one.filename))
            }
          >
            <AudioLines aria-hidden />
            <span>{meetingName(one.title || called(one.filename))}</span>
          </button>
        ))}
      </p>
    );
  if (!tool) return null;
  const { icon: Icon, label } = TOOLS[tool];
  return (
    <p className="sent-with" data-slot="sent-with">
      <Icon aria-hidden />
      {label}
    </p>
  );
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
        <SentWith message={message} />
        <div className="user-bubble ml-auto w-fit">
          <p className="whitespace-pre-wrap break-words">{message.content}</p>
        </div>
      </article>
      <div className="message-row">
        <WorkGroup
          id={message.id}
          items={[]}
          live
          began={Date.parse(message.created_at)}
          phase={{ kind: "working", label: "Working", announcement: "Working" }}
        />
      </div>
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
  /** That web search is off here was said over an earlier answer. */
  noticed?: boolean;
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
  noticed = false,
  position,
  all,
  stage,
  steps,
  onRegenerate,
  onStop,
  onAnswerNow,
  onPlan,
  onEdit,
  onBranch,
  sources,
  reads,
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
  const row = useRef<HTMLElement>(null);
  const reading = `answer:${message.id}`;
  const spoken = useSpeech(
    (state) => state.reading?.id === reading && state.status !== "off",
  );
  const routineRun = useContext(RoutineRuns).has(message.id);
  // Nobody asked just then: it says when it was.
  const told = !!message.watch && !message.watch.first;
  // A brief's own turn is just its day; nobody typed it.
  const edition =
    message.role === "user"
      ? all.find((row) => row.parent_id === message.id && row.brief)?.brief
      : undefined;
  const content = (
    <article
      ref={row}
      data-spoken={spoken || undefined}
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
        message.role !== "user"
          ? {
              // Out of view, an answer isn't laid out. Its size is remembered from while it
              // was written: without that, a finished one shrinks to 180 px for a moment,
              // and a reader further up is thrown to the end.
              containIntrinsicSize: "auto 180px",
              contentVisibility:
                message.status === "streaming" || spoken ? undefined : "auto",
            }
          : undefined
      }
      aria-busy={message.status === "streaming"}
    >
      <h2 className="sr-only">
        {message.role === "user"
          ? routineRun
            ? "Your scheduled task asked"
            : "You said"
          : told
            ? "Your watch told you"
            : `${message.model?.model_id ?? "Assistant"} replied`}
      </h2>
      {edition ? (
        <p className="brief-date">{dayLabel(edition.day)}</p>
      ) : message.role === "user" ? (
        editing === message.id ? (
          <MessageEditor
            message={message}
            draft={draft}
            onDraft={setDraft}
            onCancel={() => setEditing(null)}
            onSend={async () => {
              const sent = await onEdit(message, draft);
              if (sent) setEditing(null);
              return sent;
            }}
          />
        ) : (
          <>
            <Attachments
              message={message}
              local={attachmentLocal}
              model={selectedModel}
              fixtures={attachmentFixtures}
            />
            <RecordingReference message={message} />
            <SentWith message={message} />
            {routineRun && (
              <p
                data-slot="routine-run"
                className="mb-1 flex items-center justify-end gap-1 text-xs text-fg-3"
              >
                <CalendarClock aria-hidden className="size-3.5" />
                Scheduled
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
          {told && (
            <p className="watch-told" data-slot="watch-told">
              <BellRing aria-hidden />
              {saidAt(message.created_at)}
            </p>
          )}
          {message.brief?.weather && (
            <Weather weather={message.brief.weather} />
          )}
          <AnswerFlow
            message={message}
            sources={sources}
            reads={reads}
            stage={stage}
            steps={message.status === "streaming" ? steps : undefined}
            position={position}
            noticed={noticed}
            onRetry={() => onRegenerate(message, true)}
            onStop={onStop}
            onAnswerNow={
              message.status === "streaming" ? onAnswerNow : undefined
            }
            onPlan={onPlan}
          />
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
          <AnswerFiles message={message} />
          {replyState(message) && (
            <div
              className="mt-3 flex flex-wrap items-center gap-1 text-sm text-fg-2"
              data-slot="reply-outcome"
            >
              <span role="status">{replyState(message)}</span>
              {(message.status === "stopped" ||
                message.stats?.finish_reason === "length") &&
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
        editing !== message.id &&
        (message.kind !== "image" || message.role === "user") && (
          <div
            data-slot="message-footer"
            data-role={message.role}
            data-last={lastAssistant || undefined}
          >
            <MessageActions
              message={message}
              onRegenerateWith={(m) => onRegenerateWith?.(message, m)}
              onSearch={() => onRegenerate(message, true)}
              messages={all}
              onEdit={() => {
                setEditing(message.id);
                setDraft(message.content);
              }}
              onRegenerate={() => onRegenerate(message)}
              onBranch={onBranch}
              hideRegenerate={!!replyState(message) || !!message.watch}
              hasSources={!!sources?.length}
            />
            {message.role === "assistant" && !!sources?.length && (
              <SourcesSheet
                message={message}
                sources={sources}
                reads={reads ?? []}
              />
            )}
          </div>
        )}
      {spoken && <SpokenMarks id={reading} root={row} />}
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
