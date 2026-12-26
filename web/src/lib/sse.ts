import { useTranscripts } from "@/stores/transcripts";
import type {
  AgentInfo,
  AgentStep,
  AgentThought,
  Message,
  Detail,
  Source,
  TranscriptionEvent,
} from "./api";
import { useRuns } from "@/stores/runs";
import { cited } from "./citations";
import { LONG_READ } from "./status-words";
import type { QueryClient } from "@tanstack/react-query";
import type { Brief } from "./brief";
import type { Routine } from "./routines";
const NO_STEPS: AgentInfo = {
  tools: [],
  steps: [],
  thoughts: [],
  model_calls: 0,
  searches: 0,
  reads: 0,
  calculations: 0,
  library_searches: 0,
  project_calls: 0,
  transcript_calls: 0,
  recordings: false,
  invalid_calls: 0,
  answered_early: false,
  loop_ms: 0,
};
/** The history, and the lists of the chat's project: titles and times change. */
const refreshLists = (query: QueryClient) => {
  void query.invalidateQueries({ queryKey: ["chats"] });
  void query.invalidateQueries({ queryKey: ["folder-chats"] });
};
const attached = new Map<string, EventSource>();
const finished = new Set<string>();
function rememberFinished(id: string) {
  finished.add(id);
  if (finished.size > 256) finished.delete(finished.values().next().value!);
}
export function attachRun(
  id: string,
  chatId: string,
  snapshot: Message,
  query: QueryClient,
) {
  if (attached.has(id) || finished.has(id) || snapshot.status !== "streaming")
    return;
  useRuns.getState().put(id, {
    chatId,
    message: { ...snapshot, content: "", reasoning: null },
    stage: "waiting",
    steps: [],
  });
  const source = new EventSource("/api/runs/" + id + "/events");
  attached.set(id, source);
  let text = "",
    reasoning = "",
    frame = 0;
  // Numbers of the sources that earlier answers gave this one: only those it cites stay.
  let earlier = new Set<number>();
  let closed = false;
  const flush = () => {
    if (frame) cancelAnimationFrame(frame);
    frame = 0;
    const run = useRuns.getState().runs[id];
    if (!run) return;
    const message = {
      ...run.message,
      content: run.message.content + text,
      reasoning: (run.message.reasoning ?? "") + reasoning,
    };
    const stage = text ? "streaming" : reasoning ? "reasoning" : run.stage;
    text = "";
    reasoning = "";
    useRuns.getState().patch(id, { message, stage });
  };
  // Behind another tab there are no frames, and an answer may be read aloud from there.
  const schedule = () => {
    if (globalThis.document?.hidden) flush();
    else if (!frame) frame = requestAnimationFrame(flush);
  };
  for (const type of [
    "text.delta",
    "reasoning.delta",
    "run.started",
    "run.queued",
    "message.done",
    "message.error",
    "chat.title",
    "run.closed",
    "search.planning",
    "search.queries",
    "search.skipped",
    "search.results",
    "search.reading",
    "search.read",
    "search.done",
    "search.failed",
    "library.searching",
    "library.results",
    "library.done",
    "library.failed",
    "tool.started",
    "tool.finished",
    "thought.started",
    "thought.finished",
    "brief.gathered",
    "research.updated",
    "answer.files",
  ]) {
    source.addEventListener(type, (event) => {
      if (closed) return;
      const data = JSON.parse((event as MessageEvent<string>).data);
      if (type === "text.delta") {
        text += data.text;
        schedule();
        return;
      }
      if (type === "reasoning.delta") {
        reasoning += data.text;
        schedule();
        return;
      }
      if (type === "run.started") {
        const given = data.sources as Source[] | null | undefined;
        earlier = new Set(given?.map((source) => source.n));
        useRuns.getState().patch(id, {
          ...(given ? { sources: given } : {}),
          stage:
            data.model_loaded === false
              ? "loading-model"
              : data.input_tokens >= LONG_READ
                ? `reading:${data.input_tokens}`
                : "waiting",
        });
      }
      if (type === "run.queued")
        useRuns
          .getState()
          .patch(id, { stage: "queued", position: data.position });
      if (type === "search.done")
        useRuns
          .getState()
          .patch(id, { sources: data.sources, stage: "waiting" });
      if (type.startsWith("search.")) {
        const existing = useRuns.getState().runs[id];
        if (existing) {
          const web = existing.message.web ?? {
            status: "used" as const,
            queries: [],
            providers: [],
            timings: {},
            source_count: 0,
            plan_fallback: false,
            ranking: "keyword",
          };
          if (type === "search.queries") web.queries = data.queries;
          if (type === "search.results")
            web.providers = data.provider ? data.provider.split(", ") : [];
          if (type === "search.skipped") {
            web.status = "skipped";
            if (data.reason === "recording")
              web.notice = { code: "search_blocked_recording", message: "" };
          }
          if (type === "search.failed") {
            web.status = "failed";
            web.notice = { code: data.code, message: data.message };
          }
          if (type === "search.done") {
            web.timings = data.timings;
            web.source_count = data.sources.length;
          }
          useRuns
            .getState()
            .patch(id, { message: { ...existing.message, web: { ...web } } });
        }
        const run = useRuns.getState().runs[id];
        if (run)
          useRuns.getState().patch(id, {
            stage:
              type === "search.done" ||
              type === "search.skipped" ||
              type === "search.failed"
                ? "waiting"
                : "search",
            steps: [
              ...run.steps,
              {
                label: type.replace("search.", ""),
                detail:
                  data.url ?? data.queries?.join(" · ") ?? data.message ?? "",
                status:
                  type === "search.failed" || data.status === "failed"
                    ? "failed"
                    : "ok",
              },
            ],
          });
      }
      if (type === "thought.started" || type === "thought.finished") {
        const run = useRuns.getState().runs[id];
        if (run) {
          const agent = run.message.agent ?? NO_STEPS;
          const thoughts = [...(agent.thoughts ?? [])];
          thoughts[data.index as number] = data.thought as AgentThought;
          useRuns.getState().patch(id, {
            message: { ...run.message, agent: { ...agent, thoughts } },
            stage: type === "thought.started" ? "reasoning" : "waiting",
          });
        }
      }
      if (type === "tool.started" || type === "tool.finished") {
        const run = useRuns.getState().runs[id];
        if (run) {
          const step = data.step as AgentStep;
          const agent = run.message.agent ?? NO_STEPS;
          const agentSteps = [...(agent.steps ?? [])];
          agentSteps[data.index as number] = step;
          // The working line reads the same reading/read log as single-shot search.
          const log = [...run.steps];
          if (step.kind === "read")
            log.push({
              label: type === "tool.started" ? "reading" : "read",
              detail: step.detail,
              status: step.status === "failed" ? "failed" : "ok",
            });
          else if (step.kind === "search" && type === "tool.started")
            log.push({ label: "query", detail: step.detail, status: "ok" });
          useRuns.getState().patch(id, {
            message: {
              ...run.message,
              agent: { ...agent, steps: agentSteps },
            },
            ...(data.sources ? { sources: data.sources as Source[] } : {}),
            stage: "search",
            steps: log,
          });
        }
      }
      if (type === "brief.gathered") {
        // The weather and what each topic found, before the model writes it up.
        const run = useRuns.getState().runs[id];
        if (run)
          useRuns.getState().patch(id, {
            message: { ...run.message, brief: data.brief },
            stage: "waiting",
          });
      }
      if (type === "research.updated") {
        const run = useRuns.getState().runs[id];
        if (run)
          useRuns.getState().patch(id, {
            message: { ...run.message, research: data.research },
            stage: "waiting",
          });
      }
      if (type === "answer.files") {
        const run = useRuns.getState().runs[id];
        if (run)
          useRuns.getState().patch(id, {
            message: { ...run.message, files: data.files },
          });
      }
      if (type.startsWith("library.")) {
        const run = useRuns.getState().runs[id];
        if (run) {
          const library: NonNullable<Message["library"]> =
            type === "library.done"
              ? data.library
              : {
                  ...(run.message.library ?? {
                    status: "used",
                    queries: [],
                    timings: {},
                    source_count: 0,
                    passage_count: 0,
                  }),
                  ...(type === "library.failed"
                    ? {
                        status:
                          data.code === "library_empty"
                            ? ("skipped" as const)
                            : ("failed" as const),
                        notice: { code: data.code, message: data.message },
                      }
                    : {}),
                };
          useRuns.getState().patch(id, {
            message: { ...run.message, library },
            ...(type === "library.done" ? { sources: data.sources } : {}),
            stage: ["library.done", "library.failed"].includes(type)
              ? "waiting"
              : "search",
            steps: [
              ...run.steps,
              {
                label: type.replace("library.", ""),
                detail: "",
                status: type === "library.failed" ? "failed" : "ok",
              },
            ],
          });
        }
      }
      if (type === "message.done" || type === "message.error") {
        if (frame) cancelAnimationFrame(frame);
        frame = 0;
        text = "";
        reasoning = "";
        const message = data.message_snapshot ?? data.message;
        const ids = cited(message.content);
        const sources = useRuns.getState().runs[id]?.sources;
        useRuns.getState().patch(id, {
          message,
          ...(sources
            ? {
                sources: sources
                  .map((source) => ({ ...source, cited: ids.has(source.n) }))
                  .filter((source) => source.cited || !earlier.has(source.n)),
              }
            : {}),
          stage: "done",
        });
        void query.invalidateQueries({ queryKey: ["chat", chatId] });
        refreshLists(query);
        void query.invalidateQueries({ queryKey: ["models"] });
        // An answer may have left something waiting for you (a memory, form values).
        void query.invalidateQueries({ queryKey: ["inbox"] });
        if (message.document?.notes) {
          // Notes stand beside their recording too (Meetings).
          void query.invalidateQueries({ queryKey: ["meetings"] });
          void query.invalidateQueries({ queryKey: ["meeting"] });
        }
        if (message.brief)
          // Home shows the finished brief in the same moment the run is let go.
          query.setQueryData<Brief>(["brief"], (old) => {
            const latest = old?.latest;
            if (!latest || latest.message.id !== message.id) return old;
            return {
              ...old,
              latest: { message, sources: sources ?? latest.sources },
            };
          });
        if (
          query
            .getQueryData<Routine[]>(["routines"])
            ?.some((task) => task.chat_id === chatId)
        ) {
          void query.invalidateQueries({ queryKey: ["routines"] });
          void query.invalidateQueries({ queryKey: ["brief"] });
        }
      }
      if (type === "chat.title") {
        refreshLists(query);
        // Research is named after its plan, long before the answer is done.
        query.setQueryData<Detail>(["chat", chatId], (detail) =>
          detail
            ? { ...detail, chat: { ...detail.chat, title: data.title } }
            : detail,
        );
      }
      if (type === "run.closed") {
        closed = true;
        rememberFinished(id);
        source.close();
        attached.delete(id);
        if (frame) cancelAnimationFrame(frame);
        // Keep final rendering until the authoritative chat fetch resolves.
        void query
          .invalidateQueries({ queryKey: ["chat", chatId] })
          .then(() => {
            const final = useRuns.getState().runs[id];
            if (final && final.message.status !== "streaming") {
              // The first chat request may have captured a streaming row before
              // completion. Its late response must not replace the SSE snapshot.
              query.setQueryData<Detail>(["chat", chatId], (detail) => {
                if (!detail) return detail;
                const stored = detail.messages.find(
                  (m) => m.id === final.message.id,
                );
                if (stored && stored.status !== "streaming") return detail;
                return {
                  ...detail,
                  messages: stored
                    ? detail.messages.map((m) =>
                        m.id === final.message.id ? final.message : m,
                      )
                    : [...detail.messages, final.message],
                  sources: final.sources
                    ? { ...detail.sources, [final.message.id]: final.sources }
                    : detail.sources,
                };
              });
            }
            useRuns.getState().remove(id);
          });
        void query.invalidateQueries({ queryKey: ["active"] });
        refreshLists(query);
      }
    });
  }
  let recovering = false;
  source.onerror = () => {
    if (source.readyState !== EventSource.CLOSED || recovering) return;
    recovering = true;
    void fetch("/api/runs/active")
      .then((response) => (response.ok ? response.json() : Promise.reject()))
      .then(
        (
          active: import("./api-types").components["schemas"]["ActiveRun"][],
        ) => {
          if (!active.some((run) => run.run_id === id)) {
            closed = true;
            rememberFinished(id);
            source.close();
            attached.delete(id);
            if (frame) cancelAnimationFrame(frame);
            void query
              .invalidateQueries({ queryKey: ["chat", chatId] })
              .then(() => useRuns.getState().remove(id));
          }
        },
      )
      .catch(() => {
        /* EventSource reconnects when the network recovers. */
      });
  };
  return source;
}

const transcriptionStreams = new Map<string, EventSource>();
export function detachTranscription(id: string) {
  transcriptionStreams.get(id)?.close();
  transcriptionStreams.delete(id);
}
export function attachTranscription(attachment: import("./api").Attachment) {
  if (transcriptionStreams.has(attachment.id)) return;
  useTranscripts.getState().put(attachment);
  if (
    !attachment.transcript ||
    (!["queued", "transcribing"].includes(attachment.transcript.status) &&
      attachment.transcript.cleanup?.status !== "running")
  )
    return;
  const source = new EventSource(`/api/attachments/${attachment.id}/events`);
  transcriptionStreams.set(attachment.id, source);
  for (const type of [
    "transcription.queued",
    "transcription.started",
    "transcription.done",
    "transcription.failed",
    "transcription.cancelled",
    "cleanup.started",
    "cleanup.progress",
    "cleanup.done",
    "cleanup.failed",
    "stream.closed",
  ]) {
    source.addEventListener(type, (event) => {
      const payload = {
        type,
        data: JSON.parse((event as MessageEvent<string>).data),
      } as TranscriptionEvent;
      const item = useTranscripts.getState().attachments[attachment.id];
      if (payload.type === "transcription.started" && item?.transcript)
        useTranscripts.getState().put({
          ...item,
          transcript: {
            ...item.transcript,
            status: "transcribing",
            started_at: payload.data.started_at,
          },
        });
      if (payload.type === "transcription.queued" && item?.transcript)
        useTranscripts.getState().put({
          ...item,
          transcript: { ...item.transcript, status: "queued" },
        });
      if (payload.type === "cleanup.progress" && item?.transcript?.cleanup)
        useTranscripts.getState().put({
          ...item,
          transcript: {
            ...item.transcript,
            cleanup: {
              ...item.transcript.cleanup,
              done: payload.data.done,
              chunks: payload.data.total,
            },
          },
        });
      if ("attachment" in payload.data)
        useTranscripts
          .getState()
          .put(payload.data.attachment as import("./api").Attachment);
      if (payload.type === "stream.closed") detachTranscription(attachment.id);
    });
  }
  // EventSource resumes using Last-Event-ID after a disconnect, without polling.
}
