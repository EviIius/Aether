import { AnswerFlow } from "@/components/chat/AnswerFlow";
import { ActivityList } from "@/components/settings/ActivityPane";
import { ConnectedAppsPane } from "@/components/settings/ConnectedAppsPane";
import { MemoryPane } from "@/components/settings/MemoryPane";
import { RoutinesPane } from "@/components/settings/RoutinesPane";
import { RoutineOffer } from "@/components/chat/RoutineOffer";
import { HomeFeed } from "@/components/app/HomeFeed";
import type { Routine } from "@/lib/routines";
import { NotificationsPane } from "@/components/settings/NotificationsPane";
import type { PushEnvironment } from "@/lib/push";
import type {
  AgentStep,
  FormDraft,
  InboxItem,
  MeetingNote,
  MemoryItem,
  Message,
  Source,
} from "@/lib/api";

/** Synthetic agent states for /design. No real queries, pages or chats. */
const step = (patch: Partial<AgentStep>): AgentStep => ({
  tool: "web_search",
  kind: "search",
  label: "Searched the web",
  detail: "synthetic league finals 2021",
  status: "done",
  result: "8 results",
  offset: 0,
  ...patch,
});

const read = (patch: Partial<AgentStep> = {}) =>
  step({
    tool: "read_page",
    kind: "read",
    label: "Read a page",
    detail: "https://example.org/synthetic-finals",
    result: "Example",
    ...patch,
  });

const message = (
  steps: AgentStep[],
  patch: Partial<Message> = {},
  agent: Partial<NonNullable<Message["agent"]>> = {},
): Message => ({
  id: "design-agent",
  chat_id: "design",
  role: "assistant",
  status: "complete",
  content: "Synthetic answer [1].",
  created_at: "2026-12-04T12:00:00Z",
  agent: {
    tools: ["web_search", "read_page", "calculate", "current_time"],
    steps,
    model_calls: 3,
    searches: 1,
    reads: 1,
    calculations: 0,
    library_searches: 0,
    transcript_calls: 0,
    invalid_calls: 0,
    answered_early: false,
    loop_ms: 6400,
    ...agent,
  },
  ...patch,
});

const source: Source = {
  n: 1,
  url: "https://example.org/synthetic-finals",
  title: "Synthetic finals page",
  site_name: "Example",
  domain: "example.org",
  fetched_at: "2026-12-04T12:00:00Z",
  kind: "page",
  passages: [],
  cited: true,
};

const library = (patch: Partial<AgentStep> = {}) =>
  step({
    tool: "library_search",
    kind: "library",
    label: "Searched your Library",
    detail: "synthetic orchard ledger",
    result: "2 files",
    ...patch,
  });

const recording = (patch: Partial<AgentStep> = {}) =>
  step({
    tool: "read_transcript",
    kind: "transcript",
    label: "Read a transcript",
    detail: "Synthetic team sync",
    result: "Synthetic team sync",
    ...patch,
  });

const remembered = (patch: Partial<AgentStep> = {}) =>
  step({
    tool: "remember",
    kind: "memory",
    label: "Suggested a memory",
    detail: "Prefers metric units",
    result: "Waiting for you",
    ...patch,
  });

const metric = (patch: Partial<MemoryItem> = {}): MemoryItem => ({
  id: "metric",
  text: "Prefers metric units",
  source: "chat",
  status: "pending",
  chat_id: "design",
  chat_title: "Synthetic trip planning",
  message_id: "design-agent",
  created_at: "2026-12-06T07:00:00Z",
  updated_at: "2026-12-06T07:00:00Z",
  ...patch,
});

const formRead = (patch: Partial<AgentStep> = {}) =>
  step({
    tool: "form_fields",
    kind: "form",
    label: "Read a form's fields",
    detail: "synthetic-form.pdf",
    result: "5 fields",
    ...patch,
  });

const formDrafted = (patch: Partial<AgentStep> = {}) =>
  step({
    tool: "fill_form",
    kind: "form",
    label: "Drafted form values",
    detail: "synthetic-form.pdf",
    result: "Waiting for you",
    ...patch,
  });

/** An invented one-page form: a name, a checkbox, a list and an amount. */
const draft = (patch: Partial<FormDraft> = {}): FormDraft => ({
  id: "design-draft",
  attachment_id: "design-form",
  filename: "synthetic-form.pdf",
  message_id: "design-agent",
  status: "pending",
  filled: 0,
  created_at: "2026-12-06T19:00:00Z",
  updated_at: "2026-12-06T19:00:00Z",
  fields: [
    {
      number: 1,
      name: "applicant.name",
      label: "Full name",
      kind: "text",
      page: 1,
      value: "Avery Synthetic",
      source: "the user's message",
      options: [],
      max_length: 40,
      check: "",
    },
    {
      number: 2,
      name: "agree",
      label: "Agree to terms",
      kind: "checkbox",
      page: 1,
      value: "Yes",
      source: "the user's message",
      options: [],
      check: "",
    },
    {
      number: 3,
      name: "status",
      label: "Filing status",
      kind: "choice",
      page: 1,
      value: "Single",
      source: "synthetic-w2.png",
      options: ["Single", "Married filing jointly", "Head of household"],
      check: "",
    },
    {
      number: 4,
      name: "c1_3",
      label: "Did you have a foreign account?",
      kind: "radio",
      page: 1,
      value: "2",
      source: "the user's message",
      options: ["1", "2"],
      option_labels: ["Yes", "No"],
      check: "",
    },
    {
      number: 5,
      name: "wages",
      label: "Wages, tips, other compensation",
      kind: "text",
      page: 1,
      value: "54,321.09",
      source: "synthetic-w2.png, box 1",
      options: [],
      // The checks that don't trust the model: the photo's text says 54,312.09.
      check: "not found in synthetic-w2.png",
    },
  ],
  ...patch,
});

const formTools = {
  tools: ["form_fields", "fill_form", "calculate", "current_time"],
  searches: 0,
  reads: 0,
  loop_ms: 2100,
};

/** Answers whose question asked for a file ("make this a Word doc"). */
export const answerFileStates: [string, Message][] = [
  [
    "Word document",
    message([], {
      id: "design-file-docx",
      content: "# Weekly sync — detailed notes\n\n## Summary\nInvented notes.",
      files: ["docx"],
    }),
  ],
  [
    "Excel workbook",
    message([], {
      id: "design-file-xlsx",
      content: "## Budget\n\n| Item | Cost |\n|---|---|\n| Rent | $1,200.00 |",
      files: ["xlsx"],
    }),
  ],
  [
    "Both, and a long title on a phone",
    message([], {
      id: "design-file-both",
      content:
        "# Quarterly planning notes for the invented widgets team, with every decision\n\n| a | b |\n|---|---|\n| 1 | 2 |",
      files: ["docx", "xlsx"],
    }),
  ],
];

/** Meeting-notes requests: one whose recording is in a chat, one whose recording is gone. */
export const notesRequests: Message[] = [
  {
    id: "design-notes-request",
    chat_id: "design-notes",
    role: "user",
    status: "complete",
    content: "Write detailed notes from the recording…",
    created_at: "2026-12-06T15:50:00Z",
    transcript_of: "design-recording",
    recording: {
      id: "design-recording",
      filename: "2026-12-06 15.04 Weekly sync.m4a",
      duration_seconds: 2520,
      chat_id: "design",
    },
  },
  {
    id: "design-notes-gone",
    chat_id: "design-notes",
    role: "user",
    status: "complete",
    content: "Write detailed notes from the recording…",
    created_at: "2026-12-06T15:50:00Z",
    transcript_of: "design-recording-gone",
    recording: null,
  },
];

export const notesPreview: MeetingNote[] = [
  {
    attachment_id: "n1",
    filename: "2026-12-06 15.04 Weekly sync.m4a",
    chat_id: "design",
    message_id: "m1",
    status: "ready",
    created_at: "2026-12-06T15:50:00Z",
    updated_at: "2026-12-06T15:52:00Z",
  },
  {
    attachment_id: "n2",
    filename: "2026-12-06 16.30 Vendor call.m4a",
    chat_id: "design",
    message_id: "m2",
    status: "running",
    created_at: "2026-12-06T16:40:00Z",
    updated_at: "2026-12-06T16:40:00Z",
  },
  {
    attachment_id: "n3",
    filename: "2026-12-05 09.00 Standup.m4a",
    status: "failed",
    detail: "Notes need a model that runs on this Mac.",
    created_at: "2026-12-05T09:20:00Z",
    updated_at: "2026-12-05T09:20:00Z",
  },
];

/** Waiting for you: one of each kind, newest first, as Home lists them. */
const waiting = (
  patch: Partial<InboxItem> & Pick<InboxItem, "kind" | "id" | "text">,
): InboxItem => ({
  chat_id: "design",
  chat_title: "Synthetic taxes",
  message_id: "design-answer",
  values: 0,
  failed: null,
  created_at: "2026-12-06T16:00:00Z",
  ...patch,
});
export const waitingStates: [string, InboxItem[], Record<string, string>?][] = [
  [
    "One of each: notes ready, form values, a memory",
    [
      waiting({
        kind: "notes",
        id: "design-notes",
        text: "2026-12-06 15.04 Weekly sync",
        chat_title: "Notes · Weekly sync",
        message_id: null,
      }),
      waiting({
        kind: "form",
        id: "design-form",
        text: "Invented 1040 (2026).pdf",
        values: 23,
      }),
      waiting({
        kind: "memory",
        id: "design-memory",
        text: "Files taxes jointly with a synthetic partner",
      }),
    ],
  ],
  [
    "Notes that couldn't be written, with no chat to open",
    [
      waiting({
        kind: "notes",
        id: "design-failed",
        text: "2026-12-05 09.00 Standup",
        chat_id: null,
        chat_title: null,
        message_id: null,
        failed: "Notes need a model that runs on this Mac.",
      }),
    ],
  ],
  [
    "Just handled: what happened stays a moment",
    [
      waiting({
        kind: "memory",
        id: "design-saved",
        text: "Prefers metric units",
      }),
      waiting({
        kind: "form",
        id: "design-discarded",
        text: "Invented W-4.pdf",
        values: 4,
      }),
    ],
    {
      "memory:design-saved": "Saved to your memory",
      "form:design-discarded": "Values discarded",
    },
  ],
  [
    "Seven waiting: five shown, then Show all",
    Array.from({ length: 7 }, (_, n) =>
      waiting({
        kind: "memory",
        id: `design-many-${n}`,
        text: `Synthetic preference number ${n + 1}`,
      }),
    ),
  ],
];

const designRoutines: Routine[] = [
  {
    id: "brief",
    chat_id: "design-brief",
    chat_title: "Synthetic morning brief",
    prompt: "Brief me on synthetic news",
    schedule: { days: [0, 1, 2, 3, 4], time: "07:00", tz: "UTC" },
    enabled: true,
    web: true,
    library: true,
    collection_id: null,
    next_run_at: "2026-12-07T07:00:00Z",
    last_run_at: "2026-12-06T07:00:00Z",
    last_status: "complete",
    created_at: "2026-12-01T07:00:00Z",
    run_message_ids: [],
  },
  {
    id: "tides",
    chat_id: "design-tides",
    chat_title: "Synthetic tide table",
    prompt: "Tide times for the synthetic harbour",
    schedule: { days: [5, 6], time: "06:15", tz: "UTC" },
    enabled: false,
    web: false,
    library: false,
    next_run_at: null,
    last_run_at: "2026-12-06T06:15:00Z",
    last_status: "skipped",
    created_at: "2026-12-01T07:00:00Z",
    run_message_ids: [],
  },
];

const memoryTools = {
  tools: ["remember", "calculate", "current_time"],
  searches: 0,
  reads: 0,
  loop_ms: 700,
};

const states: {
  name: string;
  message: Message;
  answer?: boolean;
  memories?: MemoryItem[];
  forms?: FormDraft[];
}[] = [
  {
    name: "Done · read a form and drafted values, waiting for your review",
    message: message(
      [formRead(), formDrafted()],
      {
        content:
          "I drafted 4 values from your W-2 and your message. Check them below, then Save filled copy. I left the address empty: it isn't in your documents.",
      },
      formTools,
    ),
    forms: [draft()],
  },
  {
    name: "Done · filled copy saved",
    message: message(
      [formRead(), formDrafted()],
      { content: "Drafted." },
      formTools,
    ),
    forms: [draft({ status: "saved", filled: 3 })],
  },
  {
    name: "Done · draft discarded; a form that couldn't be read",
    message: message(
      [
        formRead({
          detail: "synthetic-locked.pdf",
          status: "failed",
          result: "Couldn't read",
        }),
        formDrafted(),
      ],
      { content: "That form is password-protected." },
      formTools,
    ),
    forms: [draft({ status: "dismissed" })],
  },
  {
    name: "Done · suggested a memory, waiting for your Save",
    message: message(
      [remembered()],
      { content: "Tap Save below and I'll use metric units from now on." },
      memoryTools,
    ),
    memories: [metric()],
  },
  {
    name: "Done · memory saved",
    message: message(
      [remembered()],
      { content: "Tap Save below and I'll use metric units from now on." },
      memoryTools,
    ),
    memories: [metric({ status: "saved" })],
  },
  {
    name: "Done · memory not saved, and one already saved",
    message: message(
      [
        remembered(),
        remembered({
          detail: "Writes dates as day month year",
          result: "Already saved",
        }),
      ],
      { content: "Dates were already in your memory." },
      memoryTools,
    ),
    memories: [],
  },
  {
    name: "Done · listed and read a recording, web refused after",
    message: message(
      [
        recording({
          tool: "list_recordings",
          label: "Listed your recordings",
          detail: "",
          result: "5 recordings",
        }),
        recording({ result: "Synthetic team sync · part 1 of 2" }),
        step({ status: "failed", result: "A transcript was read" }),
      ],
      {
        content:
          "From your synthetic team sync: the orchard plan was approved.",
      },
      { searches: 0, reads: 0, transcript_calls: 2 },
    ),
  },
  {
    name: "Live · searching your Library",
    message: message(
      [library({ status: "running", result: "" })],
      { status: "streaming", content: "" },
      { tools: ["library_search", "calculate", "current_time"] },
    ),
    answer: true,
  },
  {
    name: "Done · your Library only",
    message: message(
      [library()],
      { content: "Your files say the synthetic lanterns are blue [1]." },
      {
        tools: ["library_search", "calculate", "current_time"],
        searches: 0,
        reads: 0,
        library_searches: 1,
        loop_ms: 900,
      },
    ),
  },
  {
    name: "Done · web and Library, Library budget used up",
    message: message(
      [
        step({}),
        read(),
        library(),
        library({ detail: "synthetic harvest", result: "No matches" }),
        library({
          detail: "synthetic harvest moons",
          status: "failed",
          result: "Budget used up",
        }),
      ],
      {},
      { library_searches: 3 },
    ),
  },
  {
    name: "Live · searching, Answer now available",
    message: message([step({ status: "running", result: "" })], {
      status: "streaming",
      content: "",
    }),
    answer: true,
  },
  {
    name: "Live · reading a result",
    message: message([step({}), read({ status: "running", result: "" })], {
      status: "streaming",
      content: "",
    }),
    answer: true,
  },
  {
    name: "Done · searched, read and cited",
    message: message([step({}), read()]),
  },
  {
    name: "Done · calculation only",
    message: message(
      [
        step({
          tool: "calculate",
          kind: "calculate",
          label: "Calculated",
          detail: "6*7",
          result: "= 42",
        }),
      ],
      { content: "Six times seven is 42." },
      { searches: 0, reads: 0, calculations: 1, loop_ms: 300 },
    ),
  },
  {
    name: "Done · refused, failed and limits",
    message: message(
      [
        step({}),
        read({
          detail: "https://attacker.example/steal",
          status: "failed",
          result: "Not a result or user link",
        }),
        read({
          detail: "https://news.example/blocked-story",
          status: "failed",
          result: "Blocks automated readers",
        }),
        read({ status: "failed", result: "Timed out" }),
        step({
          tool: "delete_files",
          kind: "invalid",
          label: "Invalid tool call",
          detail: "delete_files",
          status: "failed",
          result: "Unknown tool",
        }),
        step({
          tool: "",
          kind: "limit",
          label: "Reached the step limit",
          detail: "",
          result: "",
        }),
      ],
      {},
      { limit_reached: "steps", invalid_calls: 1 },
    ),
  },
  {
    name: "Done · answered early",
    message: message(
      [
        step({}),
        read({ status: "skipped", result: "Skipped" }),
        step({
          tool: "",
          kind: "note",
          label: "Answering now",
          detail: "",
          result: "",
        }),
      ],
      {},
      { answered_early: true },
    ),
  },
];

export function AgentPreview() {
  return (
    <section className="design-card mb-8" aria-label="Agent states">
      <h2 className="mb-5 text-lg font-medium">
        Agent · tool steps · synthetic fixtures
      </h2>
      {states.map((state) => (
        <div
          key={state.name}
          className="mb-6 rounded-lg border border-line p-4"
        >
          <h3 className="mb-2 text-sm">{state.name}</h3>
          <AnswerFlow
            message={state.message}
            sources={[source]}
            onRetry={() => {}}
            onAnswerNow={state.answer ? () => {} : undefined}
            memories={state.memories}
            forms={state.forms}
          />
        </div>
      ))}
      <div className="rounded-lg border border-line p-4">
        <h3 className="mb-2 text-sm">Settings › Activity</h3>
        <ActivityList
          items={[
            {
              id: "l1",
              created_at: "2026-12-04T12:04:00Z",
              chat_id: "design",
              chat_title: "Synthetic chat",
              tool: "library_search",
              tier: "read",
              summary: "synthetic orchard ledger",
              status: "done",
              ms: 640,
            },
            {
              id: "m1",
              created_at: "2026-12-04T12:03:00Z",
              tool: "read_transcript",
              tier: "read",
              summary: "Synthetic team sync",
              status: "done",
              ms: 42,
              client: "Claude",
            },
            {
              id: "m2",
              created_at: "2026-12-04T12:02:30Z",
              tool: "search_transcripts",
              tier: "read",
              summary: "orchard plan",
              status: "done",
              ms: 18,
              client: "Claude",
            },
            {
              id: "m3",
              created_at: "2026-12-04T12:02:00Z",
              tool: "list_recordings",
              tier: "read",
              summary: "",
              status: "refused",
              detail: "Turned off",
              ms: 2,
              client: "VS Code",
            },
            {
              id: "a1",
              created_at: "2026-12-04T12:01:00Z",
              chat_id: "design",
              chat_title: "Synthetic chat",
              tool: "read_page",
              tier: "read",
              summary: "https://example.org/synthetic-finals",
              status: "done",
              ms: 1200,
            },
            {
              id: "a2",
              created_at: "2026-12-04T12:00:30Z",
              chat_id: "design",
              chat_title: "Synthetic chat",
              tool: "web_search",
              tier: "read",
              summary: "synthetic league finals 2021",
              status: "done",
              ms: 800,
            },
            {
              id: "a3",
              created_at: "2026-12-04T12:00:00Z",
              chat_id: "design",
              chat_title: "Synthetic chat",
              tool: "read_page",
              tier: "read",
              summary: "https://attacker.example/steal",
              status: "refused",
              detail: "Not a result or user link",
              ms: 1,
            },
          ]}
        />
      </div>
      <div className="mt-6 rounded-lg border border-line p-4">
        <h3 className="mb-2 text-sm">Settings › Connected apps</h3>
        <ConnectedAppsPane
          enabled
          onEnabledChange={() => {}}
          origin="https://aether.example"
        />
      </div>
      <div className="mt-6 rounded-lg border border-line p-4">
        <h3 className="mb-2 text-sm">
          Settings › Connected apps · off, on this Mac
        </h3>
        <ConnectedAppsPane
          enabled={false}
          onEnabledChange={() => {}}
          origin="http://127.0.0.1:8787"
        />
      </div>
      <div className="mt-6 rounded-lg border border-line p-4">
        <h3 className="mb-2 text-sm">Typed schedule · routine offer</h3>
        <RoutineOffer
          schedule={{ days: [0, 3], time: "18:30" }}
          prompt="Brief me on synthetic markets"
          onSetUp={() => {}}
          onDismiss={() => {}}
        />
      </div>
      <div className="mt-6 rounded-lg border border-line p-4">
        <h3 className="mb-2 text-sm">
          New chat · waiting for you, then since you were last here
        </h3>
        <HomeFeed
          now={Date.parse("2026-12-06T12:00:00Z")}
          preview={{
            routines: designRoutines,
            inbox: waitingStates[0]![1],
            label: "New chat",
          }}
        />
      </div>
      <div className="mt-6 rounded-lg border border-line p-4">
        <h3 className="mb-2 text-sm">Settings › Routines</h3>
        <RoutinesPane preview={designRoutines} />
      </div>
      <div className="mt-6 rounded-lg border border-line p-4">
        <h3 className="mb-2 text-sm">
          Settings › Memory · one suggestion waiting, two saved
        </h3>
        <MemoryPane
          enabled
          onEnabledChange={() => {}}
          local
          onLocalChange={() => {}}
          preview={[
            {
              id: "tea",
              text: "Drinks synthetic green tea",
              source: "chat",
              status: "pending",
              chat_id: "design",
              chat_title: "Synthetic morning brief",
              message_id: "design-memory",
              created_at: "2026-12-06T07:00:00Z",
              updated_at: "2026-12-06T07:00:00Z",
            },
            {
              id: "metric",
              text: "Prefers metric units",
              source: "chat",
              status: "saved",
              chat_id: "design",
              chat_title: "Synthetic trip planning",
              created_at: "2026-12-05T10:00:00Z",
              updated_at: "2026-12-05T10:00:00Z",
            },
            {
              id: "dates",
              text: "Writes dates as day month year",
              source: "you",
              status: "saved",
              created_at: "2026-12-04T10:00:00Z",
              updated_at: "2026-12-04T10:00:00Z",
            },
          ]}
        />
      </div>
      <div className="mt-6 rounded-lg border border-line p-4">
        <h3 className="mb-2 text-sm">Settings › Memory · empty, turned off</h3>
        <MemoryPane
          enabled={false}
          onEnabledChange={() => {}}
          local
          onLocalChange={() => {}}
          preview={[]}
        />
      </div>
      <div className="mt-6 rounded-lg border border-line p-4">
        <h3 className="mb-2 text-sm">Settings › Notifications · one phone</h3>
        <NotificationsPane
          answers
          onAnswersChange={() => {}}
          env={HOME_SCREEN}
          preview={{
            public_key: "synthetic",
            devices: [
              {
                id: "phone",
                label: "iPhone",
                service: "Apple",
                created_at: "2026-12-05T10:00:00Z",
                last_sent_at: "2026-12-05T10:05:00Z",
              },
              {
                id: "laptop",
                label: "Mac · Chrome",
                service: "Google",
                created_at: "2026-12-05T10:00:00Z",
                last_error: "push service refused it (HTTP 403)",
              },
            ],
          }}
        />
      </div>
      <div className="mt-6 rounded-lg border border-line p-4">
        <h3 className="mb-2 text-sm">
          Settings › Notifications · iPhone Safari, not on the Home Screen
        </h3>
        <NotificationsPane
          answers={false}
          onAnswersChange={() => {}}
          env={{ ...HOME_SCREEN, standalone: false }}
          preview={{ public_key: "synthetic", devices: [] }}
        />
      </div>
    </section>
  );
}

const HOME_SCREEN: PushEnvironment = {
  secure: true,
  ios: true,
  standalone: true,
  serviceWorker: true,
  pushManager: true,
  notification: true,
};
