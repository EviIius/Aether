import { useEffect, useRef, useState, type FormEvent } from "react";
import { Link } from "react-router";
import { useQuery } from "@tanstack/react-query";
import {
  ArrowUp,
  AudioLines,
  LoaderCircle,
  MessageSquare,
  MessageSquareText,
  Mic,
  MoreHorizontal,
  NotebookPen,
  X,
} from "lucide-react";
import { IconButton } from "@/components/app/IconButton";
import { Button } from "@/components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { Input } from "@/components/ui/input";
import { Loading } from "@/components/ui/loading";
import { askAboutRecording, fileRef, openRecording } from "@/lib/files";
import {
  byDay,
  clock,
  findable,
  length,
  meetings,
  named,
  questions,
  split,
  timeLabel,
  type Meeting,
  type MeetingFound,
} from "@/lib/meetings";
import { useUI } from "@/stores/ui";
import { useWriteNotes } from "./useWriteNotes";

const STATUS: Partial<Record<Meeting["status"], string>> = {
  queued: "Waiting to be written down",
  transcribing: "Being written down…",
  failed: "Couldn't be written down",
  cancelled: "Not written down",
  none: "Not written down",
};

/** "9:30 AM · 12 min · 3 decisions · 5 to do" */
function facts(meeting: Meeting) {
  const { decisions = [], actions = [] } = meeting.notes ?? {};
  return [
    timeLabel(meeting),
    length(meeting.duration_seconds),
    STATUS[meeting.status] ?? "",
    decisions.length
      ? `${decisions.length} decision${decisions.length === 1 ? "" : "s"}`
      : "",
    actions.length ? `${actions.length} to do` : "",
  ].filter(Boolean);
}

const LONG = 160;

/** The words looked for, inside a stretch of what was said: from a little before them. */
function around(text: string, words: string) {
  const first = words
    .toLowerCase()
    .split(/\s+/)
    .filter((word) => word.length > 2)
    .map((word) => text.toLowerCase().indexOf(word))
    .filter((at) => at >= 0)
    .sort((a, b) => a - b)[0];
  const from = Math.max(0, (first ?? 0) - 50);
  const cut = from ? text.indexOf(" ", from) + 1 : 0;
  const piece = text.slice(cut, cut + LONG);
  return (
    (cut ? "…" : "") +
    piece.replace(cut + LONG < text.length ? /[.,;:]?\s+\S*$/ : /$/, "") +
    (cut + LONG < text.length ? "…" : "")
  );
}

function Marked({ text, words }: { text: string; words: string }) {
  let parts: [string, boolean][] = [[text, false]];
  for (const word of words.split(/\s+/).filter((one) => one.length > 2))
    parts = parts.flatMap(([piece, hit]) =>
      hit ? [[piece, hit] as [string, boolean]] : split(piece, word),
    );
  return parts.map(([piece, hit], index) =>
    hit ? <mark key={index}>{piece}</mark> : piece,
  );
}

function Row({
  meeting,
  open,
  busy,
  onWrite,
}: {
  meeting: Meeting;
  open: boolean;
  busy: boolean;
  onWrite: () => void;
}) {
  const ready = meeting.status === "ready";
  const writing = busy || meeting.writing;
  return (
    <li className="meeting-row" data-open={open || undefined}>
      <button
        type="button"
        className="meeting-open"
        aria-label={`Open ${meeting.title}`}
        aria-current={open || undefined}
        onClick={() => void openRecording(meeting.id, meeting.title)}
      >
        <span className="meeting-title">{meeting.title}</span>
        <span className="meeting-facts">
          {facts(meeting).map((fact) => (
            <span key={fact}>{fact}</span>
          ))}
          {writing && <span data-live>Writing notes…</span>}
        </span>
        {meeting.notes?.gist && (
          <span className="meeting-gist">{meeting.notes.gist}</span>
        )}
      </button>
      <DropdownMenu>
        <DropdownMenuTrigger asChild>
          <IconButton label={`More for ${meeting.title}`}>
            <MoreHorizontal />
          </IconButton>
        </DropdownMenuTrigger>
        <DropdownMenuContent align="end">
          <DropdownMenuItem
            disabled={!ready}
            onSelect={() =>
              askAboutRecording(
                {
                  id: meeting.id,
                  name: meeting.title,
                  seconds: meeting.duration_seconds ?? undefined,
                },
                false,
              )
            }
          >
            <MessageSquareText aria-hidden /> Ask about it
          </DropdownMenuItem>
          <DropdownMenuItem disabled={!ready || writing} onSelect={onWrite}>
            <NotebookPen aria-hidden />{" "}
            {writing
              ? "Writing notes…"
              : meeting.notes
                ? "Write the notes again"
                : "Write notes"}
          </DropdownMenuItem>
          {meeting.chat_id && (
            <DropdownMenuItem asChild>
              <Link to={`/c/${meeting.chat_id}#m-${meeting.message_id}`}>
                <MessageSquare aria-hidden /> Open its chat
              </Link>
            </DropdownMenuItem>
          )}
        </DropdownMenuContent>
      </DropdownMenu>
    </li>
  );
}

/** Where words came up: each place opens the recording there. */
function Found({
  found,
  list,
  words,
}: {
  found: MeetingFound[];
  list: Meeting[];
  words: string;
}) {
  const known = new Map(list.map((meeting) => [meeting.id, meeting]));
  return found.map(({ id, moments }) => {
    const meeting = known.get(id);
    if (!meeting) return null;
    return (
      <section key={id} className="meeting-found" aria-label={meeting.title}>
        <h3>
          <span>{meeting.title}</span>
          <small>{byDay([meeting])[0]?.day}</small>
        </h3>
        <ul>
          {moments?.map((moment) => (
            <li key={moment.n}>
              <button
                type="button"
                onClick={() =>
                  void openRecording(
                    id,
                    meeting.title,
                    moment.start == null
                      ? undefined
                      : { at: moment.start, until: moment.end ?? undefined },
                  )
                }
              >
                <span className="talk-time">
                  {moment.start != null && clock(moment.start)}
                </span>
                <span>
                  <Marked text={around(moment.text, words)} words={words} />
                </span>
              </button>
            </li>
          ))}
        </ul>
      </section>
    );
  });
}

/** Meetings: every recording that was written down, day by day. One field asks about all of
 * them, and finds what was said while it's typed. */
export function MeetingsPage({
  docked = false,
  onAsk,
  onRecord,
  fixture,
  wanted,
  onOpened,
}: {
  /** The field stays at the bottom, by the thumb (phones). */
  docked?: boolean;
  /** Ask across all of them, in a new chat. False when it wasn't sent. */
  onAsk?: (question: string) => Promise<boolean>;
  /** Record one now. Left out where that can't be done. */
  onRecord?: () => void;
  /** Only for /design: what there is, and what's typed and found, without the server. */
  fixture?: { list: Meeting[]; typed?: string; found?: MeetingFound[] };
  /** The one its address names, and that it was opened. */
  wanted?: { id: string; at?: number };
  onOpened?: () => void;
}) {
  const query = useQuery({
    queryKey: ["meetings"],
    queryFn: meetings.list,
    enabled: !fixture,
    // Something is being written down, or written up: it shows when it's done.
    refetchInterval: ({ state }) =>
      state.data?.some(
        ({ status, writing }) =>
          writing || status === "queued" || status === "transcribing",
      )
        ? 4000
        : false,
  });
  const list = fixture?.list ?? query.data ?? [];
  const reader = useUI((ui) => ui.reader);
  const field = useRef<HTMLInputElement>(null);
  const [typed, setTyped] = useState(fixture?.typed ?? "");
  const [asking, setAsking] = useState(false);
  const [words, setWords] = useState(typed);
  const { write, busy } = useWriteNotes();
  useEffect(() => {
    const wait = setTimeout(() => setWords(typed.trim()), 250);
    return () => clearTimeout(wait);
  }, [typed]);
  const search = useQuery({
    queryKey: ["meetings", "search", words],
    queryFn: () => meetings.find(words),
    enabled: findable(words) && !fixture,
    placeholderData: (before) => before,
  });
  // An address with a recording in it opens that one.
  const name = list.find((one) => one.id === wanted?.id)?.title;
  useEffect(() => {
    if (!wanted || !name) return;
    void openRecording(
      wanted.id,
      name,
      wanted.at === undefined ? undefined : { at: wanted.at },
    );
    onOpened?.();
  }, [wanted?.id, wanted?.at, name]); // eslint-disable-line react-hooks/exhaustive-deps

  const send = async (text: string) => {
    if (!text.trim() || !onAsk || asking) return;
    setAsking(true);
    await onAsk(text.trim());
    setAsking(false);
  };
  const submit = (event: FormEvent) => {
    event.preventDefault();
    void send(typed);
  };
  const looking = typed.trim().length > 1;
  const ready = list.some((one) => one.status === "ready");
  const matches = looking ? named(list, typed).slice(0, 5) : [];
  const found = findable(typed.trim())
    ? (fixture?.found ?? search.data ?? [])
    : [];
  const row = (meeting: Meeting) => (
    <Row
      key={meeting.id}
      meeting={meeting}
      open={reader?.ref === fileRef.recording(meeting.id)}
      busy={busy === meeting.id}
      onWrite={() => void write(meeting)}
    />
  );
  const starts = !looking && (
    <div role="group" aria-label="Questions to start with">
      {questions(list).map((one) => (
        <button
          key={one}
          type="button"
          disabled={asking}
          onClick={() => void send(one)}
        >
          {one}
        </button>
      ))}
    </div>
  );
  const box = ready && (
    <form className="meetings-ask" role="search" onSubmit={submit}>
      {docked && starts}
      <div className="meetings-field" data-busy={asking || undefined}>
        <AudioLines aria-hidden />
        <Input
          ref={field}
          value={typed}
          onChange={(event) => setTyped(event.target.value)}
          onKeyDown={(event) => {
            if (event.key !== "Escape" || !typed) return;
            event.stopPropagation();
            setTyped("");
          }}
          placeholder="Ask, or find what was said"
          aria-label="Ask about your meetings, or find what was said"
          readOnly={asking}
          enterKeyHint="send"
          autoComplete="off"
        />
        {typed && !asking && (
          <IconButton
            label="Clear"
            type="button"
            className="meetings-clear"
            onClick={() => {
              setTyped("");
              field.current?.focus();
            }}
          >
            <X />
          </IconButton>
        )}
        <IconButton
          label="Ask"
          type="submit"
          className="meetings-send"
          disabled={!typed.trim() || asking}
        >
          {asking ? <LoaderCircle className="animate-spin" /> : <ArrowUp />}
        </IconButton>
      </div>
      {!docked && starts}
    </form>
  );
  return (
    <section
      className="meetings"
      data-docked={docked || undefined}
      aria-label="Meetings"
    >
      <div className="meetings-stage">
        <div className="meetings-column">
          <header className="meetings-head">
            <h1>Meetings</h1>
            {onRecord && (
              <Button variant="outline" onClick={onRecord}>
                <Mic aria-hidden />
                Record
              </Button>
            )}
            <p>What was said in your recordings, on this Mac only.</p>
          </header>
          {!docked && box}
          {!fixture && query.isPending ? (
            <Loading label="Loading your meetings…" height="h-20" />
          ) : query.isError && !fixture ? (
            <p className="meetings-empty" role="alert">
              Couldn’t load your meetings.{" "}
              <button type="button" onClick={() => void query.refetch()}>
                Try again
              </button>
            </p>
          ) : !list.length ? (
            <p className="meetings-empty">
              Nothing here yet. Record a meeting, or add a recording to a chat:
              once it’s written down it shows up here, and you can ask about it.
            </p>
          ) : looking ? (
            <div className="meetings-results">
              <button
                type="button"
                className="meetings-question"
                disabled={asking}
                onClick={() => void send(typed)}
              >
                <span aria-hidden>
                  <AudioLines />
                </span>
                <span>
                  Ask your meetings <b>“{typed.trim()}”</b>
                </span>
                {!docked && <kbd aria-hidden>Enter</kbd>}
              </button>
              {matches.length > 0 && (
                <section aria-label="By name">
                  <h2>By name</h2>
                  <ul className="meeting-list">{matches.map(row)}</ul>
                </section>
              )}
              {found.length > 0 ? (
                <section aria-label="What was said">
                  <h2>What was said</h2>
                  <Found found={found} list={list} words={words} />
                </section>
              ) : findable(typed.trim()) &&
                (search.isFetching || words !== typed.trim()) ? (
                <Loading label="Looking…" rows={2} />
              ) : (
                findable(typed.trim()) &&
                !matches.length && (
                  <p className="meetings-empty" role="status">
                    Nobody said anything like “{typed.trim()}”.
                  </p>
                )
              )}
            </div>
          ) : (
            byDay(list).map(({ day, items }) => (
              <section key={day} aria-label={day}>
                <h2>{day}</h2>
                <ul className="meeting-list">{items.map(row)}</ul>
              </section>
            ))
          )}
        </div>
      </div>
      {docked && box && <div className="composer-row">{box}</div>}
    </section>
  );
}

export default MeetingsPage;
