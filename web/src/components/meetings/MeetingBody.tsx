import {
  memo,
  useDeferredValue,
  useEffect,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import { Link } from "react-router";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AudioLines,
  ChevronDown,
  ChevronUp,
  Copy,
  Download,
  MessageSquare,
  MessageSquareText,
  MoreHorizontal,
  NotebookPen,
  Search,
  X,
} from "lucide-react";
import { toast } from "sonner";
import { IconButton } from "@/components/app/IconButton";
import { AnswerText } from "@/components/chat/AnswerText";
import { Button } from "@/components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { Input } from "@/components/ui/input";
import { Loading } from "@/components/ui/loading";
import { Choices } from "@/components/settings/rows";
import { askAboutRecording, closeReader, fileRef, files } from "@/lib/files";
import {
  clock,
  dayLabel,
  length,
  linesAt,
  meetings,
  split,
  timeLabel,
  type MeetingDetail,
  type MeetingLine,
  type Moment,
} from "@/lib/meetings";
import { recordingDownloadURL } from "@/lib/recording-download";
import { glideTo } from "@/lib/scroll-glide";
import { ListenButton } from "@/components/speech/ListenButton";
import { SpeechBar } from "@/components/speech/SpeechBar";
import { SpokenMarks } from "@/components/speech/SpokenMarks";
import { passages } from "@/lib/speech/passages";
import { useSpeech } from "@/lib/speech/player";
import { useWriteNotes } from "./useWriteNotes";

type Tab = "notes" | "transcript";

const Row = memo(function Row({
  line,
  words,
  named,
  lit,
  found,
}: {
  line: MeetingLine;
  words: string;
  /** Its speaker isn't the one of the line before. */
  named: boolean;
  lit: boolean;
  /** The match the arrows are on is in here. */
  found: boolean;
}) {
  return (
    <li
      className="talk-line"
      data-lit={lit || undefined}
      data-found={found || undefined}
      data-named={named || undefined}
    >
      <span className="talk-time">
        {line.start != null && clock(line.start)}
      </span>
      <p>
        {named && <b className="talk-speaker">{line.speaker}</b>}
        {split(line.text, words).map(([text, hit], index) =>
          hit ? <mark key={index}>{text}</mark> : text,
        )}
      </p>
    </li>
  );
});

/** What was said, line by line with its times: a place that an answer cites is lit, and words
 * are found as they're typed. */
function Talk({
  lines,
  moment,
  onLeave,
}: {
  lines: MeetingLine[];
  moment?: Moment & { key: number };
  /** Something else is looked for: the lit place goes out. */
  onLeave: () => void;
}) {
  const list = useRef<HTMLOListElement>(null);
  const [typed, setTyped] = useState("");
  const words = useDeferredValue(typed.trim().length > 1 ? typed.trim() : "");
  const hits = useMemo(() => {
    const wanted = words.toLowerCase();
    if (!wanted) return [];
    return lines.flatMap((line, index) =>
      line.text.toLowerCase().includes(wanted) ? [index] : [],
    );
  }, [lines, words]);
  const [at, setAt] = useState(0);
  useEffect(() => setAt(0), [words]);
  const lit = useMemo(
    () => (words ? null : linesAt(lines, moment)),
    [lines, moment, words],
  );
  const target = words ? hits[Math.min(at, hits.length - 1)] : lit?.first;
  const jumped = useRef(false);
  useLayoutEffect(() => {
    const row = target === undefined ? null : list.current?.children[target];
    const view = list.current?.closest<HTMLElement>(".meeting-page");
    if (!(row instanceof HTMLElement) || !view) return;
    const place = () => {
      const top = row.getBoundingClientRect().top;
      const from = view.getBoundingClientRect().top;
      const most = view.scrollHeight - view.clientHeight;
      const wanted = view.scrollTop + top - from - view.clientHeight * 0.28;
      return Math.max(0, Math.min(most, wanted));
    };
    // It opens at its place; from there it glides.
    if (!jumped.current) {
      jumped.current = true;
      view.scrollTop = place();
      return;
    }
    return glideTo(view, place, () => {});
  }, [target, moment?.key]);
  const step = (by: number) =>
    hits.length && setAt((at + by + hits.length) % hits.length);
  return (
    <>
      <div className="talk-find">
        <label>
          <Search aria-hidden />
          <Input
            type="search"
            value={typed}
            placeholder="Find in what was said"
            aria-label="Find in what was said"
            onChange={(event) => {
              setTyped(event.target.value);
              onLeave();
            }}
            onKeyDown={(event) => {
              if (event.key === "Enter") step(event.shiftKey ? -1 : 1);
              if (event.key === "Escape" && typed) {
                event.stopPropagation();
                setTyped("");
              }
            }}
          />
        </label>
        {words && (
          <>
            <span className="talk-count" role="status">
              {hits.length
                ? `${Math.min(at, hits.length - 1) + 1} of ${hits.length}`
                : "Nothing found"}
            </span>
            <IconButton
              label="Previous place"
              disabled={hits.length < 2}
              onClick={() => step(-1)}
            >
              <ChevronUp />
            </IconButton>
            <IconButton
              label="Next place"
              disabled={hits.length < 2}
              onClick={() => step(1)}
            >
              <ChevronDown />
            </IconButton>
          </>
        )}
      </div>
      <ol
        ref={list}
        className="talk"
        data-times={!!lines[0]?.start || undefined}
      >
        {lines.map((line, index) => (
          <Row
            key={line.n}
            line={line}
            words={words}
            named={!!line.speaker && line.speaker !== lines[index - 1]?.speaker}
            lit={!!lit && index >= lit.first && index <= lit.last}
            found={!!words && index === target}
          />
        ))}
      </ol>
    </>
  );
}

/** "Wed, Dec 16, 9:30 AM · 12 min" */
function facts(meeting: MeetingDetail) {
  const when = [dayLabel(meeting.at), timeLabel(meeting)]
    .filter(Boolean)
    .join(", ");
  return [
    meeting.added ? `Added ${when}` : when,
    length(meeting.duration_seconds),
  ]
    .filter(Boolean)
    .join(" · ");
}

/** A recording in the reader: its notes, when there are some, and what was said. */
export function MeetingBody({
  id,
  name,
  moment,
  layout = "panel",
}: {
  id: string;
  name: string;
  moment?: Moment & { key: number };
  layout?: "panel" | "sheet";
}) {
  const client = useQueryClient();
  const detail = useQuery({
    queryKey: ["meeting", id],
    queryFn: () => meetings.one(id),
    retry: false,
    // What's being written down, or written up, shows when it's done.
    refetchInterval: ({ state }) =>
      state.data &&
      (state.data.writing ||
        state.data.status === "queued" ||
        state.data.status === "transcribing")
        ? 4000
        : false,
  });
  const meeting = detail.data;
  const [chosen, setChosen] = useState<Tab | null>(null);
  // An answer's link leads to the words; opened by itself, the notes come first.
  const [seen, setSeen] = useState(moment?.key);
  const [lit, setLit] = useState(moment);
  if (moment?.key !== seen) {
    setSeen(moment?.key);
    setLit(moment);
    if (moment) setChosen("transcript");
  }
  const tab: Tab = !meeting?.written
    ? "transcript"
    : (chosen ?? (moment ? "transcript" : "notes"));
  const { write, busy } = useWriteNotes();
  const writing = busy === id || !!meeting?.writing;
  const page = useRef<HTMLDivElement>(null);
  const notes = useRef<HTMLDivElement>(null);
  const spoken = useSpeech(
    (state) => state.reading?.id === `notes:${id}` && state.status !== "off",
  );
  useEffect(() => {
    if (tab === "notes") page.current?.scrollTo({ top: 0 });
  }, [tab]);

  if (detail.isPending) return <Loading label="Opening the recording…" />;
  if (!meeting)
    return (
      <p className="p-5 text-sm text-fg-2" role="alert">
        {detail.error instanceof Error
          ? detail.error.message
          : "This recording couldn't be opened."}{" "}
        <Button variant="link" size="sm" onClick={() => void closeReader()}>
          Close
        </Button>
      </p>
    );
  const lines = meeting.lines ?? [];
  const copy = async () => {
    const text = lines
      .map((line, index) =>
        line.speaker && line.speaker !== lines[index - 1]?.speaker
          ? `${line.speaker}: ${line.text}`
          : line.text,
      )
      .join("\n\n");
    try {
      await navigator.clipboard.writeText(text);
      toast.success("Transcript copied");
    } catch {
      toast.error("Couldn't copy it.");
    }
  };
  const makeNotes = () =>
    void write(meeting).then(() =>
      client.invalidateQueries({ queryKey: ["meeting", id] }),
    );
  return (
    <div className="reader" data-slot="meeting" data-layout={layout}>
      <div className="reader-bar">
        <span className="reader-name">
          <AudioLines aria-hidden />
          <span className="reader-title">
            <span className="truncate" title={meeting.filename}>
              {meeting.title || name}
            </span>
            <span className="reader-status">{facts(meeting)}</span>
          </span>
        </span>
        <span className="flex flex-none items-center gap-1">
          {tab === "notes" && (
            <ListenButton
              id={`notes:${id}`}
              title={() => meeting.title || name}
              path={`/meetings/${id}`}
              what={() =>
                passages(notes.current?.querySelectorAll(".prose-answer") ?? [])
              }
            />
          )}
          <Button
            size="sm"
            variant="ghost"
            disabled={!lines.length}
            aria-label={`Ask about ${meeting.title || name}`}
            onClick={() =>
              askAboutRecording(
                {
                  id,
                  name: meeting.title || name,
                  seconds: meeting.duration_seconds ?? undefined,
                },
                layout === "sheet",
              )
            }
          >
            <MessageSquareText aria-hidden />
            <span className="reader-label">Ask</span>
          </Button>
          <DropdownMenu>
            <DropdownMenuTrigger asChild>
              <IconButton label="More for this recording">
                <MoreHorizontal />
              </IconButton>
            </DropdownMenuTrigger>
            <DropdownMenuContent align="end">
              {lines.length > 0 && (
                <DropdownMenuItem disabled={writing} onSelect={makeNotes}>
                  <NotebookPen aria-hidden />{" "}
                  {writing
                    ? "Writing notes…"
                    : meeting.notes
                      ? "Write the notes again"
                      : "Write notes"}
                </DropdownMenuItem>
              )}
              {meeting.notes && (
                <>
                  <DropdownMenuItem asChild>
                    <Link
                      to={`/c/${meeting.notes.chat_id}#m-${meeting.notes.message_id}`}
                      onClick={() => layout === "sheet" && void closeReader()}
                    >
                      <MessageSquare aria-hidden /> Open the notes in their chat
                    </Link>
                  </DropdownMenuItem>
                  <DropdownMenuItem asChild>
                    <a
                      href={files.download(
                        fileRef.answer(meeting.notes.message_id, "docx"),
                      )}
                      download
                    >
                      <Download aria-hidden /> Download the notes (Word)
                    </a>
                  </DropdownMenuItem>
                </>
              )}
              {meeting.chat_id && (
                <DropdownMenuItem asChild>
                  <Link
                    to={`/c/${meeting.chat_id}#m-${meeting.message_id}`}
                    onClick={() => layout === "sheet" && void closeReader()}
                  >
                    <MessageSquare aria-hidden /> Open the chat it was sent in
                  </Link>
                </DropdownMenuItem>
              )}
              {lines.length > 0 && (
                <>
                  <DropdownMenuSeparator />
                  <DropdownMenuItem onSelect={() => void copy()}>
                    <Copy aria-hidden /> Copy the transcript
                  </DropdownMenuItem>
                  <DropdownMenuItem asChild>
                    <a href={recordingDownloadURL(id, "txt")} download>
                      <Download aria-hidden /> Download the transcript
                    </a>
                  </DropdownMenuItem>
                </>
              )}
            </DropdownMenuContent>
          </DropdownMenu>
          <IconButton
            label="Close the recording"
            onClick={() => void closeReader()}
          >
            <X />
          </IconButton>
        </span>
      </div>
      {meeting.written ? (
        <div className="meeting-tabs">
          <Choices
            value={tab}
            options={[
              { value: "notes", label: "Notes" },
              { value: "transcript", label: "Transcript" },
            ]}
            onChange={(value) => setChosen(value as Tab)}
          />
        </div>
      ) : (
        lines.length > 0 && (
          <div className="meeting-offer" data-live={writing || undefined}>
            <NotebookPen aria-hidden />
            <span role="status">
              {writing
                ? "Writing the notes. They show up here in a few minutes."
                : "No notes of this one yet."}
            </span>
            {!writing && (
              <Button size="sm" variant="outline" onClick={makeNotes}>
                Write notes
              </Button>
            )}
          </div>
        )
      )}
      <div ref={page} className="meeting-page" data-tab={tab}>
        {tab === "notes" ? (
          <div
            ref={notes}
            className="meeting-notes answer-text"
            data-spoken={spoken || undefined}
          >
            <AnswerText
              text={meeting.written ?? ""}
              fallback={<Loading label="Laying out the notes…" />}
            />
            {spoken && <SpokenMarks id={`notes:${id}`} root={notes} />}
          </div>
        ) : lines.length ? (
          <Talk lines={lines} moment={lit} onLeave={() => setLit(undefined)} />
        ) : (
          <p className="meeting-none">
            {meeting.status === "ready"
              ? "No speech was found in this recording."
              : meeting.status === "queued" || meeting.status === "transcribing"
                ? "It's being written down. The words show up here when that's done."
                : "This recording wasn't written down."}
          </p>
        )}
      </div>
      {/* A sheet covers the page, and the player on it. */}
      {layout === "sheet" && <SpeechBar floating />}
    </div>
  );
}
