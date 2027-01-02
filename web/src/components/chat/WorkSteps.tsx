import { useEffect, useRef, useState, type ComponentType } from "react";
import {
  BookOpen,
  Brain,
  Calculator,
  ClipboardPen,
  Clock,
  CloudSun,
  FileAudio,
  FilePen,
  FileText,
  Globe,
  MessagesSquare,
  AppWindow,
  Newspaper,
  NotebookPen,
  OctagonAlert,
  Table2,
  Wrench,
} from "lucide-react";
import type { AgentStep, Source } from "@/lib/api";
import { sourceTitle } from "@/lib/source-name";
import {
  host,
  sqlLines,
  stepCopy,
  type Thought,
  type WorkItem,
} from "@/lib/work";
import { Findings } from "./Findings";
import { Favicon } from "./SourceIcon";

const ICONS: Partial<Record<AgentStep["kind"], ComponentType>> = {
  search: Globe,
  library: BookOpen,
  project: FileText,
  transcript: FileAudio,
  memory: Brain,
  form: ClipboardPen,
  edit: FilePen,
  page: AppWindow,
  weather: CloudSun,
  news: Newspaper,
  calculate: Calculator,
  time: Clock,
  invalid: OctagonAlert,
  limit: OctagonAlert,
};
/** A thought this long is cut after a few lines until it's asked for; one that stands
 * alone gets more room, and on a phone the whole sheet. */
const LONG = 260;
const LONG_ALONE = 900;
/** Sources listed under one search. */
const FOUND = 4;

/** What it thought. While it still thinks, the newest words stay in view. */
function ThoughtText({
  thought,
  alone,
  phone,
}: {
  thought: Thought;
  alone: boolean;
  phone: boolean;
}) {
  const [all, setAll] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  const following = useRef(true);
  useEffect(() => {
    if (thought.live && following.current && box.current)
      box.current.scrollTop = box.current.scrollHeight;
  }, [thought.live, thought.text]);
  const long =
    !thought.live &&
    !(alone && phone) &&
    thought.text.length > (alone ? LONG_ALONE : LONG);
  return (
    <>
      <div
        ref={box}
        className="work-thought"
        data-live={thought.live || undefined}
        data-findings={thought.findings || undefined}
        data-cut={long && !all ? (alone ? "long" : "short") : undefined}
        {...(thought.live && {
          role: "region",
          "aria-label": thought.findings ? "What it found" : "Model reasoning",
          tabIndex: 0,
        })}
        onScroll={(event) => {
          const el = event.currentTarget;
          following.current =
            el.scrollHeight - el.clientHeight - el.scrollTop < 40;
        }}
      >
        {thought.findings ? <Findings text={thought.text} /> : thought.text}
      </div>
      {long && (
        <button
          type="button"
          className="work-more"
          aria-expanded={all}
          onClick={() => setAll(!all)}
        >
          {all ? "Show less" : "Show all of it"}
        </button>
      )}
    </>
  );
}

function StepText({ step, sources }: { step: AgentStep; sources: Source[] }) {
  // A page's own words, or how many results: beside the step, not in it.
  const aside =
    step.status === "done" &&
    (["search", "library"].includes(step.kind) ||
      step.tool === "query_table" ||
      (step.kind === "project" && step.tool !== "read_file"))
      ? step.result
      : "";
  const words = stepCopy(aside ? { ...step, result: "" } : step);
  const found =
    step.kind === "search"
      ? (step.sources ?? []).flatMap(
          (n) => sources.find((source) => source.n === n && source.url) ?? [],
        )
      : [];
  return (
    <>
      <p className="work-words">
        {step.kind === "read" && /^https?:/.test(step.detail) ? (
          <a href={step.detail} target="_blank" rel="noopener noreferrer">
            {words}
          </a>
        ) : (
          <span>{words}</span>
        )}
        {aside && <small>{aside}</small>}
      </p>
      {step.code && <code className="work-code">{sqlLines(step.code)}</code>}
      {!!found.length && (
        <ul className="work-found">
          {found.slice(0, FOUND).map((source) => (
            <li key={source.n}>
              <a href={source.url!} target="_blank" rel="noopener noreferrer">
                <Favicon domain={source.domain} />
                <span>{sourceTitle(source)}</span>
              </a>
            </li>
          ))}
        </ul>
      )}
    </>
  );
}

/** How a stretch of the answer came about, in order: what the model thought, what it
 * looked up, what it read. */
export function WorkSteps({
  items,
  sources,
  phone,
}: {
  items: WorkItem[];
  sources: Source[];
  phone: boolean;
}) {
  return (
    <ol className="work-steps">
      {items.map((item, index) => {
        if (item.kind === "thought")
          return (
            <li key={index} className="work-step" data-kind="thought">
              <span className="work-icon" aria-hidden>
                {item.findings ? <NotebookPen /> : <i />}
              </span>
              <div>
                <ThoughtText
                  thought={item}
                  alone={items.length === 1}
                  phone={phone}
                />
              </div>
            </li>
          );
        const Icon =
          item.step.tool === "search_chats"
            ? MessagesSquare
            : item.step.tool === "query_table"
              ? Table2
              : (ICONS[item.step.kind] ?? Wrench);
        return (
          <li
            key={index}
            className="work-step"
            data-kind={item.step.kind}
            data-slot="agent-step"
            data-status={item.step.status}
          >
            <span className="work-icon" aria-hidden>
              {item.step.kind === "read" ? (
                <Favicon domain={host(item.step.detail)} />
              ) : (
                <Icon />
              )}
            </span>
            <div>
              <StepText step={item.step} sources={sources} />
            </div>
          </li>
        );
      })}
    </ol>
  );
}
