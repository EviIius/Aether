import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router";
import { Switch } from "@/components/ui/switch";
import { Textarea } from "@/components/ui/textarea";
import { api, type MeetingNote } from "@/lib/api";
import { SettingGroup } from "./rows";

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

/** Settings › Meeting notes: written by Aether when a recording's transcript is ready. */
export function MeetingNotesPane({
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
    <div className="space-y-5">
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
      </div>
      <div className="inset-group">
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
      </div>
      {!!notes?.length && (
        <SettingGroup title="Written lately">
          {notes.map((note) => (
            <div key={note.attachment_id} className="inset-row">
              <span className="inset-row-text">
                {note.chat_id ? (
                  <Link
                    to={"/c/" + note.chat_id}
                    onClick={onOpen}
                    className="inset-row-title truncate hover:underline"
                  >
                    {note.name ?? stem(note.filename)}
                  </Link>
                ) : (
                  <span className="inset-row-title truncate">
                    {note.name ?? stem(note.filename)}
                  </span>
                )}
                <span className="inset-row-hint" data-status={note.status}>
                  {NOTE_STATUS[note.status]}
                  {note.detail ? ` · ${note.detail}` : ""}
                </span>
              </span>
            </div>
          ))}
        </SettingGroup>
      )}
    </div>
  );
}
