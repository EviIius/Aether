import { HomeFeed } from "@/components/app/HomeFeed";
import { BriefCard } from "@/components/brief/BriefCard";
import { RoutineOffer, WatchOffer } from "@/components/chat/RoutineOffer";
import { ScheduledPage } from "@/components/schedule/ScheduledPage";
import type { Message, Source } from "@/lib/api";
import type { Brief, BriefWeather } from "@/lib/brief";
import type { BackgroundTask, Routine, RoutineRun } from "@/lib/routines";

/* Scheduled tasks and the daily brief, in every state, on an invented Tuesday morning. */

const now = new Date(2026, 11, 22, 9, 10);
const at = (day: number, hour: number, minute = 0, second = 0) =>
  new Date(2026, 11, day, hour, minute, second).toISOString();
const tz = "UTC";

const ran = (
  id: string,
  day: number,
  hour: number,
  seconds: number,
  more: Partial<RoutineRun> = {},
): RoutineRun => ({
  id,
  scheduled_for: at(day, hour),
  started_at: at(day, hour),
  finished_at: at(day, hour, 0, seconds),
  status: "complete",
  detail: null,
  message_id: "design",
  ...more,
});

const task = (more: Partial<Routine>): Routine => ({
  id: "task",
  chat_id: "design",
  chat_title: "Scheduled task",
  prompt: "",
  schedule: { days: [0, 1, 2, 3, 4], time: "08:00", tz },
  enabled: true,
  web: true,
  library: false,
  collection_id: null,
  next_run_at: null,
  last_run_at: null,
  last_status: null,
  created_at: at(1, 7),
  run_message_ids: [],
  kind: "chat",
  brief: null,
  retrying: false,
  runs: [],
  ...more,
});

const briefTask = task({
  id: "brief",
  chat_title: "Daily brief",
  kind: "brief",
  brief: {
    place: "Denver",
    topics: ["Small AI models", "Data rules for banks", "Rooftop gardens"],
  },
  schedule: { days: [0, 1, 2, 3, 4, 5, 6], time: "07:00", tz },
  next_run_at: at(23, 7),
  last_run_at: at(22, 7),
  last_status: "complete",
  runs: [
    ran("b3", 22, 7, 48),
    ran("b2", 21, 7, 52),
    ran("b1", 20, 7, 0, {
      status: "skipped",
      detail: "Aether wasn't running then.",
      message_id: null,
    }),
  ],
});

export const designTasks: Routine[] = [
  briefTask,
  task({
    id: "garden",
    chat_title: "What the garden co-op needs this week",
    prompt:
      "Look through this week's recordings of the garden co-op and list what has to be bought, who offered to help and what is still open.",
    schedule: { days: [1], time: "18:30", tz },
    next_run_at: at(22, 18, 30),
    last_run_at: at(15, 18, 30),
    last_status: "complete",
    runs: [ran("g1", 15, 18, 95)],
  }),
  task({
    id: "models",
    chat_title: "New small models",
    prompt: "Tell me what's new about small AI models",
    schedule: { days: [0, 1, 2, 3, 4], time: "12:00", tz },
    next_run_at: at(22, 12),
    last_run_at: at(21, 12),
    last_status: "error",
    retrying: true,
    runs: [
      ran("m1", 21, 12, 4, {
        status: "error",
        detail: "The model stopped answering.",
      }),
    ],
  }),
  task({
    id: "bank",
    chat_title: "Remind me to call the bank",
    prompt: "Remind me to call the bank",
    schedule: { days: [2], time: "09:00", date: "2026-12-23", tz },
    next_run_at: at(23, 9),
    web: false,
  }),
  task({
    id: "tides",
    chat_title: "Tide table for the harbour",
    prompt: "Tide times for the harbour",
    schedule: { days: [5, 6], time: "06:15", tz },
    enabled: false,
    last_run_at: at(13, 6, 15),
    last_status: "complete",
    runs: [ran("t1", 13, 6, 20)],
  }),
  task({
    id: "bread",
    chat_title: "Remind me to feed the starter",
    prompt: "Remind me to feed the starter",
    schedule: { days: [0], time: "20:00", date: "2026-12-21", tz },
    enabled: false,
    last_run_at: at(21, 20),
    last_status: "complete",
    runs: [ran("s1", 21, 20, 3)],
  }),
];

const watch = (
  id: string,
  title: string,
  state: Partial<NonNullable<Routine["watch"]>>,
  more: Partial<Routine> = {},
): Routine =>
  task({
    id,
    kind: "watch",
    chat_title: title,
    prompt: state.what ?? "",
    schedule: { days: [0, 1, 2, 3, 4, 5, 6], time: "00:00", tz, every: 60 },
    next_run_at: at(22, 9, 40),
    ...more,
    watch: {
      what: `Tell me when there's something new: ${title}`,
      url: null,
      once: false,
      title,
      now: "",
      checked_at: at(22, 8, 40),
      looking: false,
      ...state,
    },
  });

/** Every way a watch can stand. */
export const designWatches: Routine[] = [
  watch(
    "larch",
    "Larch 250 stock",
    {
      what: "Tell me when the Larch 250 is back in stock",
      url: "https://larch.example/bikes/larch-250",
      now: "In stock, $3,590",
      told_at: at(22, 8, 58),
      alert: { head: "Back in stock", message_id: "design", at: at(22, 8, 58) },
    },
    {
      runs: [
        ran("w2", 22, 8, 1, { scheduled_for: null, detail: "Back in stock" }),
        ran("w1", 20, 11, 6, { scheduled_for: null }),
      ],
    },
  ),
  watch("lane", "Elm Street bike lane", {
    now: "Vote planned for January 12",
  }),
  watch("class", "Spring pottery class", {
    looking: true,
    now: "Dates not announced",
  }),
  watch("hall", "Harbor hall opening", {
    problem: "it took too long to open",
  }),
  watch(
    "ferry",
    "Ferry winter times",
    { now: "Winter times are out", once: true, told_at: at(12, 9) },
    { enabled: false, next_run_at: null },
  ),
];

const others: BackgroundTask[] = [
  {
    id: "site",
    kind: "site",
    title: "Garden handbook",
    every: "Every 7 days",
    state: "ok",
    detail: "24 pages",
    next_run_at: at(27, 3),
    last_run_at: at(20, 3),
  },
  {
    id: "feed",
    kind: "feed",
    title: "Harbour notices",
    every: "Every day",
    state: "failed",
    detail: "The feed didn't answer",
    next_run_at: at(23, 3),
    last_run_at: at(22, 3),
  },
  {
    id: "notes",
    kind: "notes",
    title: "Meeting notes",
    every: "When a recording is transcribed",
    state: "off",
    detail: "",
  },
  {
    id: "backup",
    kind: "backup",
    title: "Backup",
    every: "Every night",
    state: "ok",
    detail: "",
    next_run_at: at(23, 3),
    last_run_at: at(22, 3),
  },
];

const hour = (h: number, celsius: number, sky: BriefWeather["sky"]) => ({
  at: `2026-12-22T${String(h).padStart(2, "0")}:00`,
  celsius,
  sky: sky ?? "cloud",
});
const weather: BriefWeather = {
  place: "Denver",
  source: "Apple Weather",
  fahrenheit: true,
  now: -2.2,
  feels: -6.4,
  high: 2.8,
  low: -7,
  condition: "light snow",
  sky: "snow",
  note: "Snow until 2 PM",
  hours: [
    hour(11, -1, "snow"),
    hour(14, 1.6, "cloud"),
    hour(17, 0.4, "partly"),
    hour(20, -3, "sun"),
    hour(23, -5.8, "sun"),
  ],
};

const source = (n: number, site_name: string, title: string): Source => ({
  n,
  url: `https://example.org/${n}`,
  title,
  site_name,
  domain: "example.org",
  published_at: at(22, 5),
  fetched_at: at(22, 7),
  kind: "page",
  passages: [
    {
      source_url: `https://example.org/${n}`,
      ord: 0,
      heading: "",
      selection_applied: false,
      text: `${title}. An invented passage for the design page.`,
    },
  ],
  cited: true,
});
const sources = [
  source(1, "Morning Ledger", "Larkspur 3 fits in the memory of a laptop"),
  source(2, "The Daily Kernel", "Finch 2 opens its weights"),
  source(3, "Harbour Post", "Banks get three more months for data rules"),
];

const words = `Larkspur 3 now fits on a laptop, and banks have until June for the new data rules.

### Small AI models

- **Larkspur 3 runs on an ordinary laptop.** The new version needs 6 GB of memory where the last one needed 14, and its makers say it keeps nearly all of its accuracy [1].
- **Finch 2 opens its weights.** Anyone can now download and change the model, also for commercial use [2].

### Data rules for banks

- **The deadline moves from March to June.** Banks with fewer than 500 people no longer need a yearly outside audit [3].

### Rooftop gardens

Nothing new.`;

const edition = (more: Partial<Message> = {}, seen = false): Message => ({
  id: "design",
  chat_id: "design",
  role: "assistant",
  content: words,
  status: "complete",
  created_at: at(22, 7),
  brief: {
    day: "2026-12-22",
    place: "Denver",
    weather,
    topics: ["Small AI models", "Data rules for banks", "Rooftop gardens"].map(
      (topic) => ({ topic, sources: [], problem: "" }),
    ),
    seen_at: seen ? at(22, 8) : null,
  },
  ...more,
});

const brief = (
  message: Message | null,
  routine: Partial<Routine> | null = {},
): Brief => ({
  routine: routine && { ...briefTask, ...routine },
  place: "Denver",
  topics: ["Small AI models", "Data rules for banks", "Rooftop gardens"],
  latest: message && { message: { kind: "text", ...message }, sources },
});

const step = (
  tool: string,
  detail: string,
  status: "running" | "done" | "failed",
  result = "",
) => ({
  tool,
  kind: tool as "news",
  label: "",
  detail,
  status,
  result,
  offset: 0,
  sources: [],
});
const making = (steps: ReturnType<typeof step>[], content = "") =>
  edition({
    status: "streaming",
    content,
    created_at: new Date(Date.now() - 14_000).toISOString(),
    agent: {
      tools: ["weather", "news"],
      steps,
      thoughts: [],
      model_calls: 0,
      searches: 3,
      reads: 0,
      calculations: 0,
      library_searches: 0,
      project_calls: 0,
      recordings: false,
      transcript_calls: 0,
      invalid_calls: 0,
      answered_early: false,
      loop_ms: 0,
    },
  });
const gathering = making([
  step("weather", "Denver", "running"),
  step("news", "Small AI models", "done", "4 stories"),
  step("news", "Data rules for banks", "running"),
  step("news", "Rooftop gardens", "running"),
]);
gathering.brief = { ...gathering.brief!, weather: null };

export const briefStates: [name: string, brief: Brief, story?: string][] = [
  ["Not set up", brief(null, null)],
  ["Being made · gathering", brief(gathering)],
  [
    "Being made · writing",
    brief(
      making(
        [
          step("weather", "Denver", "done"),
          step("news", "Small AI models", "done", "4 stories"),
          step("news", "Data rules for banks", "done", "2 stories"),
          step("news", "Rooftop gardens", "done", "Nothing new"),
        ],
        words.slice(0, 340),
      ),
    ),
  ],
  ["Ready", brief(edition())],
  ["Ready · a topic open", brief(edition()), "Small AI models"],
  ["Read · one line for the rest of the day", brief(edition({}, true))],
  [
    "Didn't finish · trying again",
    brief(
      edition({
        status: "error",
        content: "",
        error: {
          code: "brief_empty",
          message: "Couldn't reach the weather or the news just now.",
        },
      }),
      { retrying: true, next_run_at: at(22, 9, 20), last_status: "error" },
    ),
  ],
  [
    "Didn't finish · a model is stuck",
    brief(
      edition({
        status: "error",
        content: "",
        error: {
          code: "runtime_stuck",
          message:
            "gemma4:12b is stuck in Ollama, and qwen4:35b has to wait for it.",
        },
        model: {
          connection_id: "design",
          model_id: "qwen4:35b",
          display_name: "qwen4:35b",
        },
      }),
      { retrying: true, next_run_at: at(22, 9, 20), last_status: "error" },
    ),
  ],
];

export function SchedulePreview() {
  return (
    <>
      <section className="design-card mb-8" aria-label="Daily brief states">
        <h2 className="mb-2 text-lg font-medium">Daily brief · Home</h2>
        <p className="mb-4 text-sm text-fg-3">
          In full until it's read, then one line. Being made, it shows each
          topic as it's found.
        </p>
        {briefStates.map(([name, state, story]) => (
          <div key={name} className="mb-6" data-brief-state={name}>
            <p className="meta mb-2">{name}</p>
            <div className="max-w-[var(--thread-w)]">
              <BriefCard
                preview={{
                  brief: state,
                  now,
                  story,
                  label: `Daily brief · ${name}`,
                }}
              />
            </div>
          </div>
        ))}
      </section>
      <section className="design-card mb-8" aria-label="Scheduled states">
        <h2 className="mb-2 text-lg font-medium">Scheduled</h2>
        <p className="mb-4 text-sm text-fg-3">
          Every task under the day it runs next, one of them open, and the
          watches; then a new page with nothing on it.
        </p>
        <ScheduledPage
          preview={{
            tasks: [...designTasks, ...designWatches],
            others,
            now,
            open: "brief",
            label: "Scheduled · with tasks",
          }}
        />
        <hr className="my-8 border-line" />
        <ScheduledPage
          preview={{ tasks: [], others: [], now, label: "Scheduled · new" }}
        />
        <hr className="my-8 border-line" />
        <div className="space-y-3">
          <RoutineOffer
            schedule={{ days: [0, 3], time: "18:30" }}
            prompt="Brief me on synthetic markets"
            onSetUp={() => {}}
            onDismiss={() => {}}
          />
          <RoutineOffer
            schedule={{ days: [], date: "2026-12-23", time: "09:00" }}
            prompt="Remind me to call the bank"
            onSetUp={() => {}}
            onDismiss={() => {}}
          />
          <WatchOffer onWatch={() => {}} onDismiss={() => {}} />
        </div>
        <HomeFeed
          now={now.getTime()}
          preview={{
            routines: designTasks,
            inbox: [
              {
                kind: "watch",
                id: "larch",
                text: "Back in stock",
                chat_id: "design",
                chat_title: "Larch 250 stock",
                message_id: "design",
                values: 0,
                now: "In stock, $3,590",
                created_at: at(22, 8, 58),
              },
            ],
            label: "Ran lately",
          }}
        />
      </section>
    </>
  );
}
