import { useEffect, useRef, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import {
  ChevronDown,
  MessageCircle,
  MoreHorizontal,
  RotateCcw,
  SlidersHorizontal,
  Sunrise,
  X,
} from "lucide-react";
import { useNavigate } from "react-router";
import { AtelierMark } from "@/components/chat/AtelierMark";
import { FreeModel } from "@/components/chat/FreeModel";
import { Button } from "@/components/ui/button";
import {
  Collapsible,
  CollapsibleContent,
  CollapsibleTrigger,
} from "@/components/ui/collapsible";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { useActivityClock } from "@/hooks/useActivityClock";
import { useAskIn, useBrief } from "@/hooks/useBrief";
import { useTaskActions } from "@/hooks/useTasks";
import { useListen } from "@/components/speech/ListenButton";
import { spokenBrief } from "@/lib/speech/brief";
import { useSpeech } from "@/lib/speech/player";
import { api, type Message } from "@/lib/api";
import {
  briefName,
  dayLabel,
  degrees,
  parseBrief,
  placeOnHome,
  type Brief,
} from "@/lib/brief";
import { stuckModel } from "@/lib/errors";
import { glide } from "@/lib/glide";
import { timeOf, type Routine } from "@/lib/routines";
import type { WorkingPhase } from "@/lib/status-words";
import { took } from "@/lib/work";
import { openSchedule } from "@/stores/scheduling";
import { SkyIcon } from "./SkyIcon";
import { Topic, TopicStep, turn } from "./Stories";
import { Weather, WeatherStep } from "./Weather";

const INVITE = "brief-invite-closed";
const ARRIVED = "brief-arrived";
/** Shown this long in full, it counts as read once you go elsewhere. */
const READ_AFTER = 5000;

/** What went wrong, in the server's words. */
const reason = ({ error }: Message) =>
  error && error.message !== error.code ? error.message : "";

function stored(key: string) {
  try {
    return localStorage.getItem(key);
  } catch {
    return null;
  }
}
function store(key: string, value: string) {
  try {
    localStorage.setItem(key, value);
  } catch {
    /* Without storage it only counts until the page is closed. */
  }
}
/** Offered once, until it's set up or closed. */
function Invite({
  label = "Daily brief",
  onClose,
}: {
  label?: string;
  onClose: () => void;
}) {
  return (
    <section className="brief brief-invite" aria-label={label}>
      <span className="idea-brief-art" aria-hidden>
        <Sunrise />
      </span>
      <div>
        <h2>Start the day with a brief</h2>
        <p>
          The weather and the news you follow, written on your Mac before you're
          up.
        </p>
        <Button size="sm" onClick={() => openSchedule({ kind: "brief" })}>
          Set it up
        </Button>
      </div>
      <button
        type="button"
        className="brief-round"
        aria-label="Not interested"
        onClick={onClose}
      >
        <X aria-hidden />
      </button>
    </section>
  );
}

function Menu({ routine, making }: { routine: Routine; making: boolean }) {
  const actions = useTaskActions();
  const navigate = useNavigate();
  return (
    <DropdownMenu modal={false}>
      <DropdownMenuTrigger asChild>
        <button
          type="button"
          className="brief-round"
          aria-label="More for the daily brief"
        >
          <MoreHorizontal aria-hidden />
        </button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end">
        <DropdownMenuItem
          onSelect={() => void navigate("/c/" + routine.chat_id)}
        >
          <MessageCircle /> Open its chat
        </DropdownMenuItem>
        {!making && (
          <DropdownMenuItem onSelect={() => void actions.runNow(routine)}>
            <RotateCcw /> Make it again
          </DropdownMenuItem>
        )}
        <DropdownMenuItem onSelect={() => openSchedule({ kind: "brief" })}>
          <SlidersHorizontal /> Change what's in it…
        </DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}

/** Today's brief read aloud, every story in full. */
function Listen({ message }: { message: Message }) {
  const { can, on, label, icon, tap } = useListen({
    id: `brief:${message.id}`,
    title: () => briefName(message.brief!.day),
    path: "/",
    what: () => spokenBrief(message.brief!, message.content),
  });
  if (!can) return null;
  return (
    <button
      type="button"
      className="brief-round brief-listen"
      aria-label={on ? label : "Listen to the brief"}
      data-listening={on || undefined}
      onClick={(event) => tap(event.currentTarget)}
    >
      {icon}
    </button>
  );
}

/** What it's on while it's being made, with the time. */
function Making({
  message,
  phase,
}: {
  message: Message;
  phase?: WorkingPhase | null;
}) {
  const clock = useActivityClock(true, Date.parse(message.created_at), false);
  const steps = message.agent?.steps ?? [];
  const waits = phase?.kind === "queued" || phase?.kind === "loading";
  const label = waits
    ? phase.label.replace(/…$/, "")
    : !steps.length || steps.some((step) => step?.status === "running")
      ? "Gathering today's brief"
      : "Writing it up";
  return (
    <p className="brief-making" role="status">
      <AtelierMark think />
      <span className="work-label" data-live="">
        <span>{label}</span>
        <span className="work-shine" aria-hidden>
          <span>{label}</span>
        </span>
      </span>
      {clock.elapsed >= 3 && (
        <span className="work-time" aria-hidden>
          {took(clock.elapsed * 1000)}
        </span>
      )}
    </p>
  );
}

function Edition({
  routine,
  message,
  sources,
  phase,
  initial,
  now,
  preview,
}: {
  routine: Routine;
  message: Message;
  sources: React.ComponentProps<typeof Topic>["sources"];
  phase?: WorkingPhase | null;
  initial: "full" | "line";
  now?: Date;
  preview?: { story?: string; label?: string };
}) {
  const query = useQueryClient();
  const actions = useTaskActions();
  const askIn = useAskIn();
  const [open, setOpen] = useState(initial === "full");
  const info = message.brief!;
  const status = message.status;
  const making = status === "streaming";
  const complete = status === "complete";
  const failed = !making && !complete;
  const { lead, sections } = parseBrief(
    message.content,
    info.topics?.map(({ topic }) => topic),
  );
  const told = sections.filter((section) => section.items.length);
  const quiet = sections.filter((section) => !section.items.length);
  // Nothing to tell isn't the same as not having been able to look.
  const missed = quiet.filter(({ topic }) =>
    info.topics?.some(
      (one) =>
        one.topic === topic && one.problem && one.problem !== "Nothing new",
    ),
  );
  const nothing = quiet.filter((section) => !missed.includes(section));
  const steps = message.agent?.steps ?? [];
  // The topic that's being read aloud just now.
  const spoken = useSpeech((state) =>
    state.reading?.id === `brief:${message.id}` && state.status !== "off"
      ? state.key
      : undefined,
  );
  // The first time an edition is seen it comes in piece by piece; later it's just there.
  const [arriving, setArriving] = useState(
    () => !preview && !making && stored(ARRIVED) !== message.id,
  );
  useEffect(() => {
    if (complete && !preview) store(ARRIVED, message.id);
  }, [complete, message.id, preview]);

  const seen = () => {
    if (preview || making || info.seen_at) return;
    void api("/brief/seen", {})
      .then(() => query.invalidateQueries({ queryKey: ["brief"] }))
      .catch(() => {});
  };
  // Read, once it has been on screen a while and you leave or put the phone away. It never
  // folds up while you're looking: that's decided when Home is opened again.
  const reading = useRef(seen);
  useEffect(() => {
    reading.current = seen;
  });
  const showing = open && complete;
  useEffect(() => {
    if (!showing) return;
    const since = Date.now();
    const leave = () => {
      if (Date.now() - since >= READ_AFTER) reading.current();
    };
    const hide = () => {
      if (document.hidden) leave();
    };
    document.addEventListener("visibilitychange", hide);
    return () => {
      document.removeEventListener("visibilitychange", hide);
      leave();
    };
  }, [showing, message.id]);

  const weather = info.weather;
  const day = dayLabel(info.day);
  const name = briefName(info.day, now);
  const stuck = stuckModel(message);
  const again =
    routine.retrying && routine.next_run_at
      ? ` Trying again at ${timeOf(routine.next_run_at)}.`
      : "";
  return (
    <Collapsible
      asChild
      open={open}
      onOpenChange={(next) => {
        // The greeting and the message box make room for it, or come back.
        glide(() => {
          setOpen(next);
          setArriving(false);
        });
        if (!next) seen();
      }}
    >
      <section
        className="brief"
        aria-label={preview?.label ?? "Daily brief"}
        data-open={open || undefined}
        data-state={making ? "making" : failed ? "failed" : "ready"}
        data-arriving={arriving || undefined}
      >
        <header className="brief-head">
          <h2>
            <CollapsibleTrigger
              className="brief-toggle"
              aria-label={open ? `${day}, fold up the brief` : `Open ${name}`}
            >
              {!open && weather && (
                <span className="brief-sky" aria-hidden>
                  <SkyIcon sky={weather.sky ?? "cloud"} />
                  <b>{degrees(weather.now, weather.fahrenheit)}</b>
                </span>
              )}
              <span className="brief-day">{open ? day : name}</span>
              {!open && lead && <span className="brief-first">{lead}</span>}
              <ChevronDown aria-hidden />
            </CollapsibleTrigger>
          </h2>
          {open && complete && !preview?.story && <Listen message={message} />}
          {open && !preview?.story && (
            <Menu routine={routine} making={making} />
          )}
        </header>
        <CollapsibleContent>
          <div className="brief-body">
            {weather ? (
              <Weather weather={weather} />
            ) : (
              making &&
              info.place && (
                <WeatherStep
                  place={info.place}
                  failed={steps.some(
                    (step) =>
                      step?.kind === "weather" && step.status === "failed",
                  )}
                />
              )
            )}
            {making && !lead && <Making message={message} phase={phase} />}
            {/* Without topics the words only repeat the weather above. */}
            {lead && !(weather && !info.topics?.length) && (
              <p className="brief-lead" style={turn(2)}>
                {lead.replace(/\s*\[\d+\]/g, "")}
              </p>
            )}
            {failed ? (
              <div className="brief-problem" role="status">
                <p>
                  {status === "stopped"
                    ? "This brief was stopped."
                    : `This brief didn't get finished. ${reason(message)}`}
                  {again}
                </p>
                {stuck ? (
                  <FreeModel
                    size="sm"
                    model={stuck}
                    onFreed={() => actions.runNow(routine)}
                  >
                    Free it and try now
                  </FreeModel>
                ) : (
                  <Button
                    size="sm"
                    variant="outline"
                    onClick={() => void actions.runNow(routine)}
                  >
                    Try now
                  </Button>
                )}
              </div>
            ) : (
              <ul className="topic-list" aria-label="Topics">
                {making
                  ? (info.topics ?? []).map(({ topic }) => {
                      const section = told.find((s) => s.topic === topic);
                      return section ? (
                        <Topic
                          key={topic}
                          section={section}
                          sources={sources}
                          streaming
                        />
                      ) : (
                        <TopicStep
                          key={topic}
                          topic={topic}
                          step={steps.find(
                            (step) =>
                              step?.kind === "news" && step.detail === topic,
                          )}
                        />
                      );
                    })
                  : told.map((section, index) => (
                      <Topic
                        key={section.topic}
                        section={section}
                        sources={sources}
                        spoken={spoken === section.topic}
                        initial={preview?.story === section.topic}
                        onAsk={(headline) =>
                          askIn(
                            routine.chat_id,
                            `Tell me more about “${headline}”.`,
                          )
                        }
                        turn={3 + index}
                      />
                    ))}
              </ul>
            )}
            {!making && !failed && quiet.length > 0 && (
              <p className="brief-quiet">
                {nothing.length > 0 &&
                  `Nothing new on ${list(nothing.map(({ topic }) => topic))}. `}
                {missed.length > 0 &&
                  `Couldn't look up ${list(missed.map(({ topic }) => topic))} this time.`}
              </p>
            )}
          </div>
        </CollapsibleContent>
      </section>
    </Collapsible>
  );
}

function list(words: string[]) {
  return words.length < 2
    ? words.join("")
    : `${words.slice(0, -1).join(", ")} or ${words.at(-1)}`;
}

/** Home: today's brief. It's offered until it's set up, shows itself being made, stands in
 * full until it's read, then folds to one line for the rest of the day. */
export function BriefCard({
  preview,
}: {
  /** Only for /design, where several stand on one page. */
  preview?: { brief: Brief; now: Date; story?: string; label?: string };
}) {
  const { brief, message, sources, phase } = useBrief(preview?.brief);
  const [closed, setClosed] = useState(() => !preview && !!stored(INVITE));
  const place = placeOnHome(brief, preview?.now);
  // Decided when this edition first shows here, so it doesn't fold up under your eyes.
  const first = useRef<{ id: string; as: "full" | "line" }>(undefined);
  if (message && place !== "none" && first.current?.id !== message.id)
    first.current = { id: message.id, as: place };
  if (!brief) return null;
  if (!brief.routine)
    return closed ? null : (
      <Invite
        label={preview?.label}
        onClose={() => {
          store(INVITE, "1");
          setClosed(true);
        }}
      />
    );
  if (!message?.brief || place === "none") return null;
  return (
    <Edition
      key={message.id}
      routine={brief.routine}
      message={message}
      sources={sources}
      phase={phase}
      initial={first.current?.as ?? place}
      now={preview?.now}
      preview={preview}
    />
  );
}
