import { useRef, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Plus, Trash2, X } from "lucide-react";
import { useNavigate } from "react-router";
import { toast } from "sonner";
import { FieldRow } from "@/components/settings/rows";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { useTaskActions } from "@/hooks/useTasks";
import { api } from "@/lib/api";
import type { Brief } from "@/lib/brief";
import {
  EVERY_DAY,
  firstRun,
  toSchedule,
  type Routine,
  type When,
} from "@/lib/routines";
import { ScheduleShell } from "./ScheduleShell";
import { WhenField } from "./WhenField";

const MOST = 6;
/** A start for who hasn't a topic in mind; the news where they live comes second. */
const COMMON = [
  "World news",
  "Business",
  "Technology",
  "AI",
  "Science",
  "Sports",
  "Entertainment",
  "Health",
];
const key = (topic: string) => topic.trim().toLowerCase();
function ideas(place: string) {
  const town = place.split(",")[0]!.trim();
  const [first = "", ...others] = COMMON;
  return [first, ...(town ? [`${town} news`] : []), ...others];
}

/** What the brief follows: each topic a pill, one field to add another, and a few ideas. */
function Topics({
  topics,
  ideas,
  onChange,
}: {
  topics: string[];
  ideas: string[];
  onChange: (topics: string[]) => void;
}) {
  const [text, setText] = useState("");
  const field = useRef<HTMLInputElement>(null);
  const add = (words: string) => {
    const known = new Set(topics.map(key));
    const fresh = words
      .split(",")
      .map((topic) => topic.replace(/\s+/g, " ").trim().slice(0, 80))
      .filter(
        (topic) => topic && !known.has(key(topic)) && known.add(key(topic)),
      );
    setText("");
    if (fresh.length) onChange([...topics, ...fresh].slice(0, MOST));
  };
  const full = topics.length >= MOST;
  const shown = ideas.filter(
    (idea) => !topics.some((topic) => key(topic) === key(idea)),
  );
  return (
    <div className="topics">
      <div className="topics-field">
        {topics.map((topic) => (
          <span key={topic} className="topic">
            {topic}
            <button
              type="button"
              aria-label={`Remove ${topic}`}
              onClick={() => {
                onChange(topics.filter((other) => other !== topic));
                field.current?.focus();
              }}
            >
              <X aria-hidden />
            </button>
          </span>
        ))}
        {!full && (
          <input
            ref={field}
            type="text"
            aria-label="Add a topic"
            placeholder={
              topics.length ? "Add another" : "A topic, team or company"
            }
            enterKeyHint="done"
            autoComplete="off"
            maxLength={200}
            value={text}
            onChange={(event) => {
              if (event.target.value.includes(",")) add(event.target.value);
              else setText(event.target.value);
            }}
            onKeyDown={(event) => {
              if (event.key === "Enter" && !event.metaKey && !event.ctrlKey) {
                event.preventDefault();
                add(text);
              }
              if (event.key === "Backspace" && !text && topics.length)
                onChange(topics.slice(0, -1));
            }}
            // A phone's Done key leaves the field: what was typed still counts.
            onBlur={() => add(text)}
          />
        )}
      </div>
      {!full && shown.length > 0 && (
        <div className="topics-ideas" role="group" aria-label="Ideas">
          {shown.map((idea) => (
            <button key={idea} type="button" onClick={() => add(idea)}>
              <Plus aria-hidden />
              {idea}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}

function BriefForm({
  brief,
  open,
  onClose,
}: {
  brief: Brief;
  open: boolean;
  onClose: () => void;
}) {
  const { routine } = brief;
  const actions = useTaskActions();
  const query = useQueryClient();
  const navigate = useNavigate();
  const [when, setWhen] = useState<When>(
    routine?.schedule ?? { days: EVERY_DAY, time: "07:00" },
  );
  const [place, setPlace] = useState(brief.place);
  const [topics, setTopics] = useState(brief.topics ?? []);
  const [saving, setSaving] = useState(false);
  const valid = !!firstRun(when) && (!!place.trim() || topics.length > 0);
  const save = async () => {
    if (!valid || saving) return;
    setSaving(true);
    const saved = await actions.guard(async () => {
      const made = await api<Routine>(
        "/brief",
        {
          schedule: toSchedule(when, routine?.schedule.tz),
          settings: { place: place.trim(), topics },
          enabled: true,
        },
        "PUT",
      );
      await query.invalidateQueries({ queryKey: ["brief"] });
      if (routine) toast("Saved. The next brief will have it.");
      else {
        // The first one starts now, so there's something to read a minute from here.
        void actions.runNow(made);
        void navigate("/");
      }
    });
    setSaving(false);
    if (saved) onClose();
  };
  return (
    <ScheduleShell
      open={open}
      title="Daily brief"
      description="The weather and the news you follow, waiting on Home when you get up."
      onClose={onClose}
      onSubmit={() => void save()}
      foot={
        <>
          {routine && (
            <Button
              type="button"
              variant="ghost"
              className="schedule-remove"
              onClick={() => {
                onClose();
                void actions.remove(routine);
              }}
            >
              <Trash2 aria-hidden />
              Stop it
            </Button>
          )}
          <Button type="submit" disabled={!valid || saving}>
            {routine ? "Save" : "Start my daily brief"}
          </Button>
        </>
      }
    >
      <section className="schedule-part" aria-label="News">
        <h3>News on</h3>
        <Topics topics={topics} ideas={ideas(place)} onChange={setTopics} />
      </section>
      <section className="schedule-part" aria-label="Weather">
        <h3>Weather</h3>
        <div className="inset-group">
          <FieldRow title="Place">
            <Input
              aria-label="Place"
              placeholder="City"
              maxLength={80}
              autoComplete="address-level2"
              enterKeyHint="done"
              value={place}
              onChange={(event) => setPlace(event.target.value)}
              onKeyDown={(event) => {
                if (event.key !== "Enter" || event.metaKey || event.ctrlKey)
                  return;
                event.preventDefault();
                event.currentTarget.blur();
              }}
            />
          </FieldRow>
        </div>
      </section>
      <section className="schedule-part" aria-label="When">
        <h3>When</h3>
        <WhenField
          value={when}
          onChange={setWhen}
          once={false}
          first={(moment) =>
            routine
              ? `The next one comes ${moment}`
              : `One comes right away, then ${moment}`
          }
        />
      </section>
    </ScheduleShell>
  );
}

/** Set up the daily brief, or change what's in it and when it comes. */
export function BriefSheet({
  open,
  onClose,
}: {
  open: boolean;
  onClose: () => void;
}) {
  const brief = useQuery({
    queryKey: ["brief"],
    queryFn: () => api<Brief>("/brief"),
  });
  // What it opened with: a brief finishing meanwhile mustn't undo what's being typed.
  const first = useRef<Brief>(undefined);
  first.current ??= brief.data;
  if (first.current)
    return <BriefForm brief={first.current} open={open} onClose={onClose} />;
  if (!brief.isError) return null; // A moment, seldom: Home and the page load it first.
  return (
    <ScheduleShell
      open={open}
      title="Daily brief"
      description="The weather and the news you follow"
      onClose={onClose}
      onSubmit={() => void brief.refetch()}
      foot={<Button type="submit">Try again</Button>}
    >
      <p className="text-sm text-fg-2">Couldn't open it just now.</p>
    </ScheduleShell>
  );
}
