import { useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { AnswerFlow } from "@/components/chat/AnswerFlow";
import { DraftBody } from "@/components/reader/DraftBody";
import type { AgentStep, Message } from "@/lib/api";
import type { FileDraft, FilePreview } from "@/lib/file-drafts";
import fixtures from "./fixtures/edits.json";

type Fixture = { draft: FileDraft; preview: FilePreview };
const { steps, csv, ...FILES } = fixtures as unknown as Record<
  "word" | "sheet" | "slides" | "text" | "steps" | "csv",
  Fixture
>;

const step = (patch: Partial<AgentStep>): AgentStep => ({
  tool: "open_file",
  kind: "edit",
  label: "Opened a file",
  detail: "Room rental.docx",
  status: "done",
  result: "",
  offset: 0,
  sources: [],
  ...patch,
});

const answer = (
  content: string,
  draft: FileDraft,
  patch: Partial<Message> = {},
): Message => ({
  id: draft.message_id,
  chat_id: "design",
  role: "assistant",
  status: "complete",
  content,
  created_at: "2026-12-22T19:00:00Z",
  agent: {
    tools: ["open_file", "edit_file", "calculate", "current_time"],
    steps: [
      step({ detail: draft.filename }),
      step({
        tool: draft.changes[0].text
          ? "edit_sheet"
          : draft.kind === "sheet"
            ? "edit_cells"
            : "edit_file",
        detail: draft.filename,
        result: `${draft.changes.length} changes to review`,
      }),
    ],
    model_calls: 3,
    searches: 0,
    reads: 0,
    calculations: 0,
    library_searches: 0,
    project_calls: 0,
    recordings: false,
    transcript_calls: 0,
    invalid_calls: 0,
    answered_early: false,
    loop_ms: 5200,
  },
  ...patch,
});

/** A draft in another state, under an id of its own. */
const as = (id: string, draft: FileDraft, patch: Partial<FileDraft>) => ({
  ...draft,
  id,
  message_id: `message-${id}`,
  ...patch,
});
const word = FILES.word.draft;
const many = as("design-edit-many", FILES.text.draft, {
  filename: "Seed list.md",
  changes: Array.from({ length: 14 }, (_, index) => ({
    id: index + 1,
    kind: "change" as const,
    place: "Seeds to order",
    text: "",
    pieces: [
      { kind: "same" as const, text: `- Synthetic seed ${index + 1}, ` },
      { kind: "out" as const, text: "10 g" },
      { kind: "in" as const, text: "15 g" },
    ],
  })),
});

const states: [string, Message, FileDraft][] = [
  [
    "Waiting · a Word document",
    answer(
      "I've drafted the new rent and due date, two typo fixes, a rule about shoes, a short section on parking, and a lamp in the table.",
      word,
    ),
    word,
  ],
  [
    "Waiting · a spreadsheet, with the totals that follow",
    answer(
      "I've drafted a row for December and October's food at $382.50. The totals follow by themselves.",
      FILES.sheet.draft,
    ),
    FILES.sheet.draft,
  ],
  [
    "Waiting · a pivot table, its chart and looks",
    answer(
      "I've drafted a pivot table by month and a line chart of it. Amounts over 150 are red, and the largest come first.",
      steps.draft,
    ),
    steps.draft,
  ],
  [
    "Waiting · a CSV, which becomes a workbook",
    answer(
      "I've drafted an Excel file of your orders with a total and a pie chart.",
      csv.draft,
    ),
    csv.draft,
  ],
  [
    "Waiting · a presentation",
    answer(
      "I've drafted the new month, taken the seeds out of the budget and added a slide with next steps.",
      FILES.slides.draft,
    ),
    FILES.slides.draft,
  ],
  [
    "Waiting · many changes",
    answer("I've drafted 15 g for every kind of seed.", many),
    many,
  ],
  ...(
    [
      [
        "Applied · one of them left out",
        as("design-edit-applied", FILES.text.draft, {
          status: "applied",
          undoable: true,
          changes: FILES.text.draft.changes.map((change, index) => ({
            ...change,
            applied: index !== 1,
          })),
        }),
      ],
      [
        "Discarded",
        as("design-edit-gone", FILES.text.draft, { status: "dismissed" }),
      ],
      [
        "Saved · the workbook made of a CSV",
        as("design-edit-saved", csv.draft, {
          status: "applied",
          undoable: true,
          made: "doc:design-orders",
          made_name: "orders.xlsx",
          changes: csv.draft.changes.map((change) => ({
            ...change,
            applied: true,
          })),
        }),
      ],
      [
        "Gone on from · its changes are on a later card too",
        as("design-edit-moved", steps.draft, { went_on: true }),
      ],
    ] as [string, FileDraft][]
  ).map(([name, draft]): [string, Message, FileDraft] => [
    name,
    answer("I've drafted the changes to your list.", draft),
    draft,
  ]),
];

/** Changes a model drafted to files, waiting, applied and discarded, and the reader with them
 * marked. Invented files; made by the server's own code (scripts/make_reader_preview.py). */
export function EditsPreview() {
  const client = useQueryClient();
  useState(() => {
    for (const { draft, preview } of [...Object.values(FILES), steps, csv]) {
      const kept = draft.changes.map((change) => change.id).join();
      const brief = draft.changes[0].text ? ["brief"] : [];
      for (const [key, data] of [
        [["file-drafts", draft.message_id], [draft]],
        [["file-preview", draft.id, draft.updated_at, kept, ...brief], preview],
      ] as const) {
        client.setQueryDefaults([...key], {
          staleTime: Infinity,
          gcTime: Infinity,
        });
        client.setQueryData([...key], data);
      }
    }
    return true;
  });
  return (
    <section className="design-card mb-8" aria-label="Changes to files">
      <h2 className="mb-5 text-lg font-medium">
        Changes to files · invented files
      </h2>
      {states.map(([name, message, draft]) => (
        <div key={name} className="mb-6 rounded-lg border border-line p-4">
          <h3 className="mb-2 text-sm">{name}</h3>
          <AnswerFlow message={message} onRetry={() => {}} edits={[draft]} />
        </div>
      ))}
      <div className="grid gap-4 lg:grid-cols-2">
        {Object.values(FILES).map(({ draft }) => (
          <div
            key={draft.id}
            className="h-[560px] overflow-hidden rounded-xl border border-line"
          >
            <DraftBody
              fileRef={draft.ref}
              name={draft.filename}
              draft={{ id: draft.id, message: draft.message_id }}
            />
          </div>
        ))}
      </div>
    </section>
  );
}
