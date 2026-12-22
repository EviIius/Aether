import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Switch } from "@/components/ui/switch";
import { Textarea } from "@/components/ui/textarea";
import { api, type MeetingNote } from "@/lib/api";
import { describeSchedule, nextRunLabel, type Routine } from "@/lib/routines";

const NOTE_STATUS: Record<MeetingNote["status"], string> = {
  running: "Writing now…",
  ready: "Ready",
  failed: "Couldn't write",
  skipped: "Skipped",
};

/** "2026-12-06 15.04 Weekly sync.m4a" -> "2026-12-06 15.04 Weekly sync" */
const stem = (filename: string) => filename.replace(/\.[^./]+$/, "");

/** Entries in a names-and-terms list: lines that aren't blank or a "#" heading. */
export const termCount = (text: string) =>
  text.split("\n").filter((line) => line.trim() && !line.trim().startsWith("#"))
    .length;

/** Meeting notes: written by Aether when a recording's transcript is ready. */
export function MeetingNotesGroup({
  on,
  onChange,
  onOpen,
  preview,
  terms = "",
  onTermsChange = () => {},
}: {
  on: boolean;
  onChange: (value: boolean) => void;
  onOpen?: () => void;
  preview?: MeetingNote[];
  terms?: string;
  onTermsChange?: (value: string) => void;
}) {
  const [count, setCount] = useState(() => termCount(terms));
  const state = useQuery({
    queryKey: ["notes"],
    queryFn: () => api<MeetingNote[]>("/notes"),
    enabled: !preview && on,
    refetchInterval: (query) =>
      query.state.data?.some((note) => note.status === "running")
        ? 4000
        : false,
  });
  const notes = preview ?? (on ? state.data : []);
  return (
    <section aria-labelledby="meeting-notes" className="space-y-2">
      <h3 id="meeting-notes" className="font-medium">
        Meeting notes
      </h3>
      <div className="inset-group">
        <label className="inset-row">
          <span className="inset-row-text">
            <span className="inset-row-title">
              Write notes when a recording is transcribed
            </span>
            <span className="inset-row-hint">
              Summary, topics, decisions and action items, in a chat of their
              own under Meeting notes, with a note to your phone. Written on
              this Mac, from recordings transcribed after you turn this on.
            </span>
          </span>
          <Switch checked={on} onCheckedChange={onChange} />
        </label>
        <div className="inset-row">
          <span className="inset-row-text">
            <label htmlFor="notes-terms" className="inset-row-title">
              Names and terms
            </label>
            <span id="notes-terms-hint" className="inset-row-hint">
              People, teams, systems and acronyms, with how transcripts mishear
              them. One per line, like Avery: runs the budget (heard as
              &quot;Avary&quot;). Lines starting with # are headings. Notes get
              only the entries a transcript mentions, and only from models on
              this Mac.
            </span>
          </span>
          <span className="shrink-0 text-xs text-fg-3" aria-live="polite">
            {count === 1 ? "1 entry" : `${count} entries`}
          </span>
        </div>
        <div className="ctl-prompt">
          <Textarea
            id="notes-terms"
            aria-describedby="notes-terms-hint"
            rows={6}
            spellCheck={false}
            maxLength={20000}
            defaultValue={terms}
            placeholder={'# My team\nAvery: runs the budget (heard as "Avary")'}
            onChange={(event) => setCount(termCount(event.target.value))}
            onBlur={(event) => {
              if (event.target.value !== terms)
                onTermsChange(event.target.value);
            }}
          />
        </div>
        {notes?.map((note) => (
          <div key={note.attachment_id} className="inset-row">
            <span className="inset-row-text">
              {note.chat_id ? (
                <Link
                  to={"/c/" + note.chat_id}
                  onClick={onOpen}
                  className="inset-row-title truncate hover:underline"
                >
                  {stem(note.filename)}
                </Link>
              ) : (
                <span className="inset-row-title truncate">
                  {stem(note.filename)}
                </span>
              )}
              <span className="inset-row-hint" data-status={note.status}>
                {NOTE_STATUS[note.status]}
                {note.detail ? ` · ${note.detail}` : ""}
              </span>
            </span>
          </div>
        ))}
      </div>
    </section>
  );
}

/** Settings › Routines: every scheduled chat in one list, and meeting notes. */
export function RoutinesPane({
  onOpen,
  preview,
  notes = false,
  onNotesChange = () => {},
  terms = "",
  onTermsChange = () => {},
  notesPreview,
}: {
  onOpen?: () => void;
  preview?: Routine[];
  notes?: boolean;
  onNotesChange?: (value: boolean) => void;
  terms?: string;
  onTermsChange?: (value: string) => void;
  notesPreview?: MeetingNote[];
}) {
  const query = useQueryClient();
  const state = useQuery({
    queryKey: ["routines"],
    queryFn: () => api<Routine[]>("/routines"),
    enabled: !preview,
  });
  const routines = preview ?? state.data;
  const [busy, setBusy] = useState(false);
  const act = async (work: () => Promise<unknown>, done: string) => {
    setBusy(true);
    try {
      await work();
      toast(done);
    } catch (error) {
      toast.error(
        error instanceof Error && error.message
          ? error.message
          : "Something went wrong. Try again.",
      );
    } finally {
      setBusy(false);
      void query.invalidateQueries({ queryKey: ["routines"] });
    }
  };
  return (
    <div className="space-y-5">
      <p className="text-sm text-fg-2">
        A routine is a chat that asks the same thing on a schedule and sends the
        start of each answer to your phone. Make one from a chat's menu › Repeat
        on a schedule…, or type “every weekday at 7, brief me on…” in a chat.
      </p>
      {routines?.length ? (
        <ul className="space-y-2" aria-label="Routines">
          {routines.map((routine) => (
            <li
              key={routine.id}
              className="flex flex-wrap items-center gap-2 rounded-lg border border-line p-3"
            >
              <div className="min-w-0 flex-1 basis-60">
                <Link
                  to={"/c/" + routine.chat_id}
                  onClick={onOpen}
                  className="block truncate font-medium hover:underline"
                >
                  {routine.chat_title}
                </Link>
                <p className="text-xs text-fg-2">
                  {describeSchedule(routine.schedule)} ·{" "}
                  {routine.enabled
                    ? nextRunLabel(routine.next_run_at)
                    : "Paused"}
                  {routine.web ? " · searches the web" : ""}
                </p>
                <p className="truncate text-xs text-fg-3">“{routine.prompt}”</p>
              </div>
              <div className="ml-auto flex shrink-0 flex-wrap gap-1">
                <Button
                  variant="outline"
                  disabled={busy}
                  aria-label={`Run “${routine.chat_title}” now`}
                  onClick={() =>
                    void act(
                      () => api(`/routines/${routine.id}/run`, {}),
                      "Running now. The answer goes to its chat.",
                    )
                  }
                >
                  Run now
                </Button>
                <Button
                  variant="outline"
                  disabled={busy}
                  aria-label={`${routine.enabled ? "Pause" : "Resume"} “${routine.chat_title}”`}
                  onClick={() =>
                    void act(
                      () =>
                        api(
                          `/routines/${routine.id}`,
                          { enabled: !routine.enabled },
                          "PATCH",
                        ),
                      routine.enabled ? "Routine paused" : "Routine resumed",
                    )
                  }
                >
                  {routine.enabled ? "Pause" : "Resume"}
                </Button>
                <Button
                  variant="ghost"
                  disabled={busy}
                  className="text-danger"
                  aria-label={`Stop repeating “${routine.chat_title}”`}
                  onClick={() =>
                    void act(
                      () => api(`/routines/${routine.id}`, undefined, "DELETE"),
                      "Routine removed. The chat stays.",
                    )
                  }
                >
                  Remove
                </Button>
              </div>
            </li>
          ))}
        </ul>
      ) : (
        <p className="text-sm text-fg-3">
          {state.isLoading && !preview ? "Loading…" : "No routines yet."}
        </p>
      )}
      <MeetingNotesGroup
        on={notes}
        onChange={onNotesChange}
        onOpen={onOpen}
        preview={notesPreview}
        terms={terms}
        onTermsChange={onTermsChange}
      />
    </div>
  );
}
