import { useEffect, useState } from "react";
import {
  Collapsible,
  CollapsibleContent,
  CollapsibleTrigger,
} from "@/components/ui/collapsible";
import {
  BookOpen,
  Brain,
  Calculator,
  ChevronDown,
  ClipboardPen,
  Clock,
  CloudSun,
  FileAudio,
  FileText,
  Globe,
  OctagonAlert,
  Wrench,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import type {
  AgentStep,
  FormDraft,
  PageDraft,
  MemoryItem,
  Message,
  Source,
} from "@/lib/api";
import { MemoryApproval, suggestions } from "./MemoryApproval";
import { FormDrafts, drafted } from "./FormDrafts";
import { PageDrafts, draftedPage } from "./PageDrafts";
import { revealBrowser } from "@/lib/browser";
import { Favicon } from "./CitationPill";

export function host(value: string) {
  try {
    return new URL(value).hostname.replace(/^www\./, "");
  } catch {
    return value;
  }
}

/** One line per tool call, in the words the person would use. */
export function stepCopy(step: AgentStep) {
  const result = step.result ? ` · ${step.result}` : "";
  switch (step.kind) {
    case "search":
      if (step.status === "running") return `Searching “${step.detail}”…`;
      if (step.status === "skipped")
        return `Skipped searching “${step.detail}”`;
      if (step.status === "failed")
        return `Search didn't work: “${step.detail}”${result}`;
      return `Searched “${step.detail}”${result}`;
    case "read": {
      const site = host(step.detail);
      if (step.status === "running") return `Reading ${site}…`;
      if (step.status === "skipped") return `Skipped ${site}`;
      if (step.status === "failed")
        return `Couldn't read ${site}${
          step.result && step.result !== "Couldn't read the page"
            ? ` · ${step.result.charAt(0).toLowerCase()}${step.result.slice(1)}`
            : ""
        }`;
      return `Read ${site}`;
    }
    case "calculate":
      if (step.status === "running") return `Calculating ${step.detail}…`;
      if (step.status === "failed")
        return `Couldn't calculate ${step.detail}${result}`;
      return `Calculated ${step.detail} ${step.result}`.trim();
    case "time":
      return step.status === "running"
        ? "Checking the date and time…"
        : "Checked the date and time";
    case "transcript":
      return transcriptCopy(step, result);
    case "library":
      if (step.status === "running")
        return `Searching your Library for “${step.detail}”…`;
      if (step.status === "skipped")
        return `Skipped searching your Library for “${step.detail}”`;
      if (step.status === "failed")
        return `Couldn't search your Library for “${step.detail}”${result}`;
      return `Searched your Library for “${step.detail}”${result}`;
    case "form":
      if (step.tool === "fill_form") {
        if (step.status === "running")
          return `Drafting values for ${step.detail}…`;
        if (step.status !== "done")
          return `Couldn't draft values for ${step.detail}${result}`;
        return `Drafted values for ${step.detail} for your review`;
      }
      if (step.status === "running")
        return `Reading the fields of ${step.detail}…`;
      if (step.status !== "done")
        return `Couldn't read the fields of ${step.detail}${result}`;
      return `Read the fields of ${step.detail}${result}`;
    case "page":
      if (step.tool === "open_page") {
        if (step.status === "running")
          return "Opening the page in Aether's browser…";
        if (step.status !== "done") return `Couldn't open the page${result}`;
        return `Opened ${step.detail} in Aether's browser`;
      }
      if (step.tool === "look_at_page") {
        if (step.status === "running") return "Looking at the page…";
        if (step.status !== "done") return `Couldn't see the page${result}`;
        return `Looked at ${step.detail}`;
      }
      if (step.tool === "scroll_page") {
        if (step.status === "running") return "Scrolling the page…";
        if (step.status !== "done") return `Couldn't scroll the page${result}`;
        return `Scrolled through ${step.detail}`;
      }
      if (step.tool === "fill_page") {
        if (step.status === "running") return "Drafting values for the page…";
        if (step.status !== "done")
          return `Couldn't draft values for the page${result}`;
        return `Drafted values for ${step.detail} for your review`;
      }
      if (step.status === "running") return "Reading the page's fields…";
      if (step.status !== "done") return `Couldn't read the page${result}`;
      return `Read the fields of ${step.detail}${result}`;
    case "weather":
      if (step.status === "running")
        return `Checking the weather in ${step.detail}…`;
      if (step.status !== "done")
        return `Couldn't get the weather for ${step.detail}${result}`;
      return `Checked the weather in ${step.detail}${result}`;
    case "memory":
      if (step.status === "running") return "Suggesting a memory…";
      if (step.status !== "done")
        return `Couldn't suggest “${step.detail}”${result}`;
      if (step.result === "Already saved")
        return `Already remembered “${step.detail}”`;
      return `Suggested remembering “${step.detail}”`;
    case "invalid":
      return `Invalid tool call${step.result ? ` (${step.result})` : ""}`;
    default:
      return step.label;
  }
}

function transcriptCopy(step: AgentStep, result: string) {
  const failed = step.status === "failed" || step.status === "skipped";
  if (step.tool === "read_transcript") {
    if (step.status === "running") return "Reading a transcript…";
    if (failed) return `Couldn't read that recording${result}`;
    return `Read the transcript of “${step.detail}”${
      step.result.includes(" · part ")
        ? ` · ${step.result.split(" · ")[1]}`
        : ""
    }`;
  }
  if (step.tool === "search_transcripts") {
    if (step.status === "running")
      return `Searching your recordings for “${step.detail}”…`;
    if (failed)
      return `Couldn't search your recordings for “${step.detail}”${result}`;
    return `Searched your recordings for “${step.detail}”${result}`;
  }
  const matching = step.detail ? ` matching “${step.detail}”` : "";
  if (step.status === "running") return "Looking through your recordings…";
  if (failed) return `Couldn't list your recordings${result}`;
  return `Listed your recordings${matching}${result}`;
}

const ICONS = {
  search: Globe,
  read: FileText,
  library: BookOpen,
  transcript: FileAudio,
  memory: Brain,
  form: ClipboardPen,
  page: Globe,
  weather: CloudSun,
  calculate: Calculator,
  time: Clock,
  invalid: OctagonAlert,
  limit: OctagonAlert,
  note: Wrench,
} as const;

const LIMITS = {
  steps: "step limit",
  searches: "search limit",
  reads: "page limit",
  time: "time limit",
  context: "context limit",
} as const;

export function agentSummary(message: Message) {
  const agent = message.agent;
  if (!agent) return "";
  const done = (agent.steps ?? []).filter((s) => s.status === "done");
  const searches = done.filter((s) => s.kind === "search").length;
  const reads = done.filter((s) => s.kind === "read").length;
  const library = done.filter((s) => s.kind === "library").length;
  const transcripts = done.filter((s) => s.tool === "read_transcript").length;
  const looked = done.filter(
    (s) => s.kind === "transcript" && s.tool !== "read_transcript",
  ).length;
  const remembered = done.filter((s) => s.kind === "memory").length;
  const weather = done.filter((s) => s.kind === "weather").length;
  const drafted = done.some((s) => s.tool === "fill_form");
  const formRead = done.some((s) => s.tool === "form_fields");
  const pageDrafted = done.some((s) => s.tool === "fill_page");
  const pageRead = done.some((s) => s.tool === "page_fields");
  const others = done.filter((s) =>
    ["calculate", "time"].includes(s.kind),
  ).length;
  const calculations = done.filter((s) => s.kind === "calculate").length;
  const parts: string[] = [];
  if (searches)
    parts.push(`Searched the web${searches > 1 ? ` ${searches}×` : ""}`);
  if (reads)
    parts.push(
      `${parts.length ? "read" : "Read"} ${reads} page${reads === 1 ? "" : "s"}`,
    );
  if (library)
    parts.push(
      `${parts.length ? "searched" : "Searched"} your Library${library > 1 ? ` ${library}×` : ""}`,
    );
  if (looked && !transcripts)
    parts.push(`${parts.length ? "looked" : "Looked"} through your recordings`);
  if (transcripts)
    parts.push(
      `${parts.length ? "read" : "Read"} ${transcripts} transcript${transcripts === 1 ? "" : "s"}`,
    );
  if (weather)
    parts.push(`${parts.length ? "checked" : "Checked"} the weather`);
  if (drafted)
    parts.push(`${parts.length ? "drafted" : "Drafted"} form values`);
  else if (formRead) parts.push(`${parts.length ? "read" : "Read"} a form`);
  if (pageDrafted)
    parts.push(`${parts.length ? "drafted" : "Drafted"} values for the page`);
  else if (pageRead)
    parts.push(`${parts.length ? "read" : "Read"} the page's fields`);
  if (remembered)
    parts.push(
      `${parts.length ? "suggested" : "Suggested"} ${remembered === 1 ? "a memory" : `${remembered} memories`}`,
    );
  if (others && !parts.length)
    parts.push(
      others === calculations
        ? "Calculated"
        : calculations
          ? `Used ${others} tools`
          : "Checked the time",
    );
  else if (others) parts.push(`${others} more`);
  if (!parts.length) parts.push("Tried the tools");
  if (agent.loop_ms) parts.push(`${(agent.loop_ms / 1000).toFixed(1)} s`);
  if (agent.answered_early) parts.push("answered early");
  else if (agent.limit_reached)
    parts.push(`stopped at the ${LIMITS[agent.limit_reached]}`);
  return parts.join(" · ");
}

export function liveLabel(steps: AgentStep[]) {
  const running = [...steps].reverse().find((s) => s.status === "running");
  if (running) return stepCopy(running);
  return "Working…";
}

/** Answers that already brought the browser up once; closing it keeps it closed. */
const shown = new Set<string>();

export function AgentActivity({
  message,
  sources,
  onAnswerNow,
  memories,
  forms,
  pages,
}: {
  message: Message;
  sources: Source[];
  onAnswerNow?: () => void;
  /** Only for /design: the memory list instead of asking the server. */
  memories?: MemoryItem[];
  /** Only for /design: form drafts instead of asking the server. */
  forms?: FormDraft[];
  /** Only for /design: page drafts instead of asking the server. */
  pages?: PageDraft[];
}) {
  const agent = message.agent!;
  const steps = agent.steps ?? [];
  const streaming = message.status === "streaming";
  const working = steps.some((s) => s.status === "running");
  const live = streaming && (working || !message.content);
  const [open, setOpen] = useState(live);
  const [asked, setAsked] = useState(false);
  useEffect(() => setOpen(live), [live]);
  // While the model opens or reads a page, show it beside the chat (on a computer).
  const onPage =
    streaming &&
    steps.some(
      (s) =>
        s.status === "running" &&
        ["open_page", "page_fields", "look_at_page", "scroll_page"].includes(
          s.tool ?? "",
        ),
    );
  useEffect(() => {
    if (onPage && !shown.has(message.id)) {
      shown.add(message.id);
      revealBrowser();
    }
  }, [onPage, message.id]);
  const domains = Array.from(
    new Set([
      ...steps
        .filter((s) => s.kind === "read" && s.status === "done")
        .map((s) => host(s.detail)),
      ...sources.filter((s) => s.cited).map((s) => s.domain),
    ]),
  )
    .filter(Boolean)
    .slice(0, 4);
  const canAnswer =
    streaming && live && !!onAnswerNow && !agent.answered_early && !asked;
  return (
    <div className="mb-4 text-xs text-fg-2" data-testid="agent-activity">
      <Collapsible open={open} onOpenChange={setOpen} className="py-1">
        <div className="flex flex-wrap items-center gap-2">
          <CollapsibleTrigger
            data-slot="activity-trigger"
            className="flex min-h-11 min-w-0 cursor-pointer items-center gap-2 text-left"
          >
            {domains.length ? (
              <span className="flex gap-1">
                {domains.map((domain, index) => (
                  <span
                    key={domain}
                    data-slot="activity-favicon"
                    data-stagger={index}
                  >
                    <Favicon domain={domain} />
                  </span>
                ))}
              </span>
            ) : steps.some((s) => s.kind === "library") ? (
              <BookOpen className="size-4" />
            ) : steps.length && steps.every((s) => s.kind === "memory") ? (
              <Brain className="size-4" />
            ) : (
              <Wrench className="size-4" />
            )}
            <span
              data-slot="activity-label"
              data-live={live || undefined}
              role={live ? "status" : undefined}
              className="min-w-0 break-words"
            >
              {live ? liveLabel(steps) : agentSummary(message)}
            </span>
            <ChevronDown
              data-slot="activity-chevron"
              className="size-3 shrink-0"
            />
          </CollapsibleTrigger>
          {canAnswer && (
            <Button
              type="button"
              variant="outline"
              size="sm"
              className="ml-auto min-h-9 text-xs"
              onClick={() => {
                setAsked(true);
                onAnswerNow?.();
              }}
            >
              Answer now
            </Button>
          )}
        </div>
        <CollapsibleContent>
          <ol className="space-y-2 border-t border-line pt-3">
            {steps.map((step, index) => {
              const Icon = ICONS[step.kind] ?? Wrench;
              return (
                <li
                  key={index}
                  data-slot="agent-step"
                  data-status={step.status}
                  className="flex items-start gap-2 break-words"
                >
                  <Icon className="mt-0.5 size-3.5 shrink-0" aria-hidden />
                  <span className="min-w-0">{stepCopy(step)}</span>
                </li>
              );
            })}
          </ol>
        </CollapsibleContent>
      </Collapsible>
      {suggestions(steps).length > 0 && (
        <MemoryApproval steps={suggestions(steps)} preview={memories} />
      )}
      {drafted(steps) && <FormDrafts messageId={message.id} preview={forms} />}
      {draftedPage(steps) && (
        <PageDrafts messageId={message.id} preview={pages} />
      )}
    </div>
  );
}
