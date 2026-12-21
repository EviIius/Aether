import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { ReaderBody } from "@/components/reader/Reader";
import {
  DictateButton,
  MeetingRecorder,
  UnfinishedRecordings,
} from "@/components/chat/Dictation";
import fixtures from "./fixtures/reader.json";
import { FilesPage } from "@/components/files/FilesPage";

const REFS = Object.keys(fixtures) as (keyof typeof fixtures)[];

/** The reader's three editors with invented garden files (made by the server's own
 * readers from server/tests/fixtures/documents), so their look is on /design. */
export function ReaderPreview() {
  const client = useQueryClient();
  // Seed the reader's queries once, before the first render, and never refetch them.
  useState(() => {
    for (const ref of REFS) {
      for (const [key, data] of [
        ["file-info", fixtures[ref].info],
        ["file-model", fixtures[ref].model],
      ] as const) {
        client.setQueryDefaults([key, ref], {
          staleTime: Infinity,
          gcTime: Infinity,
        });
        client.setQueryData([key, ref], data);
      }
    }
    return true;
  });
  return (
    <section className="design-card mb-8" aria-label="File reader">
      <h2 className="mb-2 text-lg font-medium">
        File reader · Word, Excel and PowerPoint
      </h2>
      <p className="mb-4 text-sm text-fg-3">
        Beside the chat on a computer, full screen on a phone. PDFs use pdf.js
        and are checked in tests/reader.spec.ts.
      </p>
      <div className="grid gap-4 lg:grid-cols-3">
        {REFS.map((ref) => (
          <div
            key={ref}
            className="h-[520px] overflow-hidden rounded-xl border border-line"
          >
            <ReaderBody fileRef={ref} />
          </div>
        ))}
      </div>
    </section>
  );
}

/** The microphone's states and the meeting recorder's, without a microphone. */
export function DictationPreview() {
  return (
    <section className="design-card mb-8" aria-label="Dictation">
      <h2 className="mb-2 text-lg font-medium">
        Dictation and meeting recording
      </h2>
      <p className="mb-4 text-sm text-fg-3">
        The microphone beside Send: ready, live words, recording for the Mac,
        writing the words, and unavailable.
      </p>
      <div className="mb-6 flex flex-wrap items-center gap-6">
        {(["idle", "live", "recording", "writing", "unavailable"] as const).map(
          (state) => (
            <div key={state} className="flex flex-col items-center gap-1">
              <DictateButton
                value=""
                onValue={() => {}}
                transcriptionReady
                preview={state}
              />
              <span className="meta">{state}</span>
            </div>
          ),
        )}
      </div>
      <div className="mb-4 max-w-2xl">
        <p className="meta mb-1">unfinished (the page closed mid-meeting)</p>
        <UnfinishedRecordings
          onAttach={() => {}}
          preview={[
            {
              id: "design-1",
              name: "Meeting 2026-12-16 14.05.webm",
              type: "audio/webm",
              started: Date.UTC(2026, 11, 16, 19, 5),
              updated: Date.UTC(2026, 11, 16, 19, 47),
              seconds: 2534,
              bytes: 9_800_000,
            },
          ]}
        />
      </div>
      {(["recording", "paused", "starting", "problem"] as const).map(
        (state) => (
          <div key={state} className="mb-4 max-w-2xl">
            <p className="meta mb-1">{state}</p>
            <MeetingRecorder
              preview={state}
              onDone={() => {}}
              onClose={() => {}}
            />
          </div>
        ),
      )}
    </section>
  );
}

/** Files with invented garden files (and the empty state). */
export function FilesPreview() {
  const today = new Date();
  const at = (days: number, hour: number) =>
    new Date(
      today.getFullYear(),
      today.getMonth(),
      today.getDate() - days,
      hour,
      5,
    ).toISOString();
  return (
    <section className="design-card mb-8" aria-label="Files page">
      <h2 className="mb-2 text-lg font-medium">Files</h2>
      <p className="mb-4 text-sm text-fg-3">
        Aether&apos;s own documents, sheets and decks, from the sidebar.
      </p>
      <div className="overflow-hidden rounded-xl border border-line">
        <FilesPage
          fixture={[
            {
              id: "design-word",
              ref: "doc:design-word",
              name: "Garden plot plan.docx",
              kind: "word",
              bytes: 14_200,
              created_at: at(3, 9),
              updated_at: at(0, 14),
            },
            {
              id: "design-sheet",
              ref: "doc:design-sheet",
              name: "Seed budget.xlsx",
              kind: "sheet",
              bytes: 8_900,
              created_at: at(5, 9),
              updated_at: at(1, 18),
            },
            {
              id: "design-slides",
              ref: "doc:design-slides",
              name: "Garden co-op spring.pptx",
              kind: "slides",
              bytes: 41_300,
              created_at: at(9, 9),
              updated_at: at(4, 11),
            },
            {
              id: "design-pdf",
              ref: "doc:design-pdf",
              name: "Plot rules (signed).pdf",
              kind: "pdf",
              bytes: 220_000,
              created_at: at(40, 9),
              updated_at: at(40, 9),
            },
          ]}
        />
      </div>
      <div className="mt-4 overflow-hidden rounded-xl border border-line">
        <FilesPage fixture={[]} />
      </div>
    </section>
  );
}
