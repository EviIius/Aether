import {
  useEffect,
  useId,
  useLayoutEffect,
  useRef,
  useState,
  type RefObject,
} from "react";
import { ChevronRight, List, Minus, Plus, X } from "lucide-react";
import { SheetHead } from "@/components/app/SheetHead";
import { Choices } from "@/components/settings/rows";
import { Button } from "@/components/ui/button";
import { Collapsible, CollapsibleContent } from "@/components/ui/collapsible";
import {
  Drawer,
  DrawerContent,
  DrawerDescription,
  DrawerTitle,
} from "@/components/ui/drawer";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { useActivityClock } from "@/hooks/useActivityClock";
import { useMediaQuery } from "@/hooks/useMediaQuery";
import type { Message, Source } from "@/lib/api";
import { focusBack } from "@/lib/focus-back";
import {
  checkedSummary,
  DEPTHS,
  headings,
  looking,
  MOST_QUESTIONS,
  progress,
  questionNow,
  questionsOf,
  researchNow,
  researchSummary,
  type Depth,
  type Research as Info,
  type ResearchChange,
  type ResearchQuestion,
} from "@/lib/research";
import type { WorkingPhase } from "@/lib/status-words";
import { took } from "@/lib/work";
import { AtelierMark } from "./AtelierMark";
import { SourceIcon } from "./SourceIcon";
import { WorkLabel } from "./WorkGroup";

/** A question's place in the plan, a ring that turns while it's looked into, a tick. */
function Mark({ question }: { question: ResearchQuestion }) {
  const state = question.state ?? "waiting";
  return (
    <span className="research-mark" data-state={state} aria-hidden>
      {state === "skipped" ? (
        <Minus />
      ) : (
        <svg viewBox="0 0 18 18">
          <circle className="research-ring" cx="9" cy="9" r="6.5" />
          {!["waiting", "done"].includes(state) && (
            <circle
              className="research-arc"
              cx="9"
              cy="9"
              r="6.5"
              pathLength="100"
            />
          )}
          {state === "done" && (
            <path
              className="research-tick"
              d="M5.6 9.3 8 11.6l4.5-5"
              pathLength="20"
            />
          )}
        </svg>
      )}
    </span>
  );
}

/** The sites a question's pages are from, each once. */
function Sites({ question, sources }: Row) {
  const seen = new Set<string>();
  const shown = (question.sources ?? []).flatMap((n) => {
    const source = sources.find((item) => item.n === n);
    if (!source || seen.has(source.domain)) return [];
    seen.add(source.domain);
    return [source];
  });
  if (!shown.length) return null;
  return (
    <span className="source-icons" aria-hidden>
      {shown.slice(0, 3).map((source) => (
        <SourceIcon key={source.n} source={source} />
      ))}
    </span>
  );
}

type Row = { question: ResearchQuestion; sources: Source[] };

/** Every question, and under it what's happening or what was found. */
function Questions({
  info,
  sources,
  cut = false,
}: {
  info: Info;
  sources: Source[];
  /** Findings get two lines; the details show all of them. */
  cut?: boolean;
}) {
  return (
    <ol className="research-list" data-cut={cut || undefined}>
      {questionsOf(info).map((question, index) => {
        const now = questionNow(question);
        return (
          <li
            key={index}
            className="research-row"
            data-state={question.state}
            data-added={question.added || undefined}
          >
            <Mark question={question} />
            <div>
              <p className="research-question">{question.text}</p>
              <Collapsible open={!!(now || question.finding)}>
                <CollapsibleContent>
                  <p className="research-found">
                    <Sites question={question} sources={sources} />
                    <span>
                      {question.finding && question.state === "done"
                        ? question.finding
                        : now}
                    </span>
                  </p>
                </CollapsibleContent>
              </Collapsible>
            </div>
          </li>
        );
      })}
    </ol>
  );
}

/** One question of the plan, open for changes where it stands. */
function PlanRow({
  value,
  index,
  onChange,
  onFocus,
  onEnter,
  onRemove,
  field,
}: {
  value: string;
  index: number;
  onChange: (text: string) => void;
  onFocus: () => void;
  onEnter: () => void;
  onRemove: () => void;
  field: (el: HTMLTextAreaElement | null) => void;
}) {
  const box = useRef<HTMLTextAreaElement>(null);
  useLayoutEffect(() => {
    const el = box.current;
    if (!el) return;
    const fit = () => {
      el.style.height = "auto";
      el.style.height = `${el.scrollHeight}px`;
    };
    fit();
    const watch = new ResizeObserver(fit);
    watch.observe(el.parentElement!);
    return () => watch.disconnect();
  }, [value]);
  return (
    <li className="research-row">
      <span className="research-number" aria-hidden>
        {index + 1}
      </span>
      <textarea
        ref={(el) => {
          box.current = el;
          field(el);
        }}
        className="research-question"
        aria-label={`Question ${index + 1}`}
        rows={1}
        maxLength={300}
        placeholder="What else should it look into?"
        value={value}
        onFocus={onFocus}
        onChange={(event) => onChange(event.target.value.replace(/\n/g, " "))}
        onKeyDown={(event) => {
          if (event.nativeEvent.isComposing) return;
          if (event.key === "Enter") {
            event.preventDefault();
            if (value.trim()) onEnter();
          }
          if (event.key === "Backspace" && !value) {
            event.preventDefault();
            onRemove();
          }
        }}
      />
      <button
        type="button"
        className="research-remove"
        aria-label={`Remove question ${index + 1}`}
        onClick={onRemove}
      >
        <X aria-hidden />
      </button>
    </li>
  );
}

/** The plan, before it starts: change the questions and how deep it goes, or let it begin
 * by itself. The countdown ends as soon as one is touched, on any device it's open on. */
function Plan({
  info,
  onChange,
  onStop,
}: {
  info: Info;
  onChange: (change: ResearchChange) => Promise<unknown>;
  onStop?: () => void;
}) {
  const serial = useRef(0);
  const [rows, setRows] = useState(() =>
    questionsOf(info).map((q) => ({ key: serial.current++, text: q.text })),
  );
  const [depth, setDepth] = useState<Depth>(info.depth ?? "standard");
  const [holding, setHeld] = useState(false);
  const held = holding || !info.starts_at;
  const [started, setStarted] = useState(false);
  const fields = useRef(new Map<number, HTMLTextAreaElement>());
  const [focus, setFocus] = useState<number>();
  useLayoutEffect(() => {
    if (focus === undefined) return;
    const el = fields.current.get(focus);
    el?.focus();
    el?.setSelectionRange(el.value.length, el.value.length);
    setFocus(undefined);
  }, [focus]);
  // How much of the wait is over already, when the chat was opened in the middle of it.
  const [wait] = useState(() => {
    const left = Date.parse(info.starts_at ?? "") - Date.now();
    return Math.min(15_000, Math.max(0, left || 0));
  });
  const hold = () => {
    if (held || started) return;
    setHeld(true);
    void onChange({ hold: true, start: false });
  };
  const change = (next: typeof rows) => {
    hold();
    setRows(next);
  };
  const add = (after = rows.length - 1) => {
    if (rows.length >= MOST_QUESTIONS) return;
    const key = serial.current++;
    change([
      ...rows.slice(0, after + 1),
      { key, text: "" },
      ...rows.slice(after + 1),
    ]);
    setFocus(key);
  };
  const remove = (index: number) => {
    change(rows.filter((_, n) => n !== index));
    const next = rows[index - 1] ?? rows[index + 1];
    if (next) setFocus(next.key);
  };
  const questions = rows.map((row) => row.text.trim()).filter(Boolean);
  const start = async () => {
    if (!questions.length || started) return;
    setStarted(true);
    // Only what was changed: an untouched plan keeps its own search words.
    const same =
      questions.join("\n") ===
      questionsOf(info)
        .map((q) => q.text)
        .join("\n");
    const ok = await onChange({
      ...(same ? {} : { questions }),
      ...(depth === info.depth ? {} : { depth }),
      hold: false,
      start: true,
    });
    if (ok === false) setStarted(false);
  };
  return (
    <div className="research-plan">
      <ol className="research-list">
        {rows.map((row, index) => (
          <PlanRow
            key={row.key}
            index={index}
            value={row.text}
            field={(el) => {
              if (el) fields.current.set(row.key, el);
              else fields.current.delete(row.key);
            }}
            onChange={(text) =>
              change(
                rows.map((old) =>
                  old.key === row.key ? { ...old, text } : old,
                ),
              )
            }
            onFocus={hold}
            onEnter={() => add(index)}
            onRemove={() => remove(index)}
          />
        ))}
      </ol>
      {rows.length < MOST_QUESTIONS && (
        <button type="button" className="research-add" onClick={() => add()}>
          <Plus aria-hidden />
          Add a question
        </button>
      )}
      <div className="research-foot">
        <div className="research-depth">
          <Choices
            value={depth}
            options={DEPTHS}
            onChange={(value) => {
              hold();
              setDepth(value as Depth);
            }}
          />
          <span>{DEPTHS.find((item) => item.value === depth)?.note}</span>
        </div>
        <div className="research-keys">
          {onStop && (
            <Button type="button" variant="ghost" onClick={onStop}>
              Cancel
            </Button>
          )}
          <Button
            type="button"
            className="research-start"
            disabled={!questions.length || started}
            onClick={() => void start()}
          >
            {!held && !started && (
              <i aria-hidden style={{ animationDelay: `${wait - 15_000}ms` }} />
            )}
            <span>Start</span>
          </Button>
        </div>
      </div>
      {!held && !started && (
        <p className="sr-only" role="status">
          The research starts by itself in a few seconds, unless you change the
          plan.
        </p>
      )}
    </div>
  );
}

/** A long report's headings, to jump to one. */
function Contents({
  text,
  card,
}: {
  text: string;
  card: RefObject<HTMLElement | null>;
}) {
  const titles = headings(text);
  if (titles.length < 3) return null;
  return (
    <DropdownMenu modal={false}>
      <DropdownMenuTrigger asChild>
        <button type="button" className="research-contents">
          <List aria-hidden />
          Contents
        </button>
      </DropdownMenuTrigger>
      <DropdownMenuContent
        align="end"
        className="research-contents-menu"
        onCloseAutoFocus={(event) => event.preventDefault()}
      >
        {titles.map((title, index) => (
          <DropdownMenuItem
            key={index}
            onSelect={() => {
              const found = card.current
                ?.closest(".answer-flow")
                ?.querySelectorAll(".prose-answer h2");
              const still =
                document.documentElement.dataset.reduceMotion === "always" ||
                matchMedia("(prefers-reduced-motion: reduce)").matches;
              found?.[index]?.scrollIntoView({
                block: "start",
                behavior: still ? "instant" : "smooth",
              });
            }}
          >
            {title}
          </DropdownMenuItem>
        ))}
      </DropdownMenuContent>
    </DropdownMenu>
  );
}

/** Deep research, over its report: a plan you can change, then each question as it's looked
 * into, then one quiet line. A tap on the line shows what was looked into: in a sheet on a
 * phone, right below on a computer. */
export function Research({
  message,
  info,
  sources = [],
  phase,
  onPlan,
  onAnswerNow,
  onStop,
}: {
  message: Message;
  info: Info;
  sources?: Source[];
  /** What the answer waits for: the model in use by another chat, or loading. */
  phase?: WorkingPhase | null;
  onPlan?: (change: ResearchChange) => Promise<unknown>;
  onAnswerNow?: () => void;
  onStop?: () => void;
}) {
  const phone = useMediaQuery("(max-width: 639px)");
  const live = message.status === "streaming";
  const planned = live && info.state === "planned";
  // It folds into one line at the report's first words: before them there'd be nothing else
  // to look at, and what was found is worth reading meanwhile.
  const card = live && looking(info, !!message.content.trim());
  const [open, setOpen] = useState(false);
  const [wanted, setWanted] = useState(false);
  const [asked, setAsked] = useState(false);
  // Once folded it stays that way.
  useEffect(() => setOpen(false), [card]);
  const details = useId();
  const box = useRef<HTMLElement>(null);
  const button = useRef<HTMLButtonElement>(null);
  const began = Date.parse(info.started_at ?? message.created_at);
  const clock = useActivityClock(live && !planned, began);
  const waits =
    live && (phase?.kind === "queued" || phase?.kind === "loading")
      ? phase.label
      : undefined;
  const label = live
    ? (waits ?? researchNow(info))
    : researchSummary(info, message.status);
  const known = questionsOf(info).length > 0;
  const read = questionsOf(info).some((q) => q.state === "done" && q.pages);
  const mark = (
    <span className="work-mark" data-on={live || undefined} aria-hidden>
      {live && (
        <AtelierMark
          key={String(planned)}
          think={info.state === "planning"}
          once={planned}
        />
      )}
    </span>
  );
  const words = (
    <>
      <WorkLabel text={label} live={live && !planned} />
      {live && !planned && clock.elapsed >= 3 && (
        <span className="work-time" aria-hidden>
          {took(clock.elapsed * 1000)}
        </span>
      )}
    </>
  );
  const all = (
    <>
      <Questions info={info} sources={sources} />
      {checkedSummary(info) && (
        <p className="research-checked">{checkedSummary(info)}</p>
      )}
    </>
  );
  return (
    <section
      ref={box}
      className="research"
      data-card={card || undefined}
      data-state={live ? info.state : message.status}
      aria-label="Deep research"
    >
      {live && (
        <span role="status" className="sr-only">
          {waits ?? researchNow(info)}
        </span>
      )}
      {card ? (
        <header className="research-head">
          {mark}
          <div>
            <h3>{info.title || "Deep research"}</h3>
            <p className="research-now">{words}</p>
          </div>
        </header>
      ) : (
        <div className="work-line">
          {known ? (
            <button
              ref={button}
              type="button"
              className="work-toggle"
              aria-expanded={open}
              aria-controls={open && !phone ? details : undefined}
              aria-haspopup={phone ? "dialog" : undefined}
              onClick={() => {
                setWanted(true);
                setOpen(!open);
              }}
            >
              {mark}
              {words}
              <ChevronRight className="work-chevron" aria-hidden />
            </button>
          ) : (
            <div className="work-toggle">
              {mark}
              {words}
            </div>
          )}
          {!live && <Contents text={message.content} card={box} />}
        </div>
      )}
      <Collapsible open={card}>
        <CollapsibleContent className="research-body">
          {planned && onPlan ? (
            <Plan info={info} onChange={onPlan} onStop={onStop} />
          ) : (
            <>
              <Questions info={info} sources={sources} cut />
              <div className="research-foot">
                <span className="research-count">
                  {info.pages
                    ? `${info.pages} ${info.pages === 1 ? "page" : "pages"} read`
                    : "Finding pages"}
                </span>
                {onAnswerNow && read && !asked && info.state !== "writing" && (
                  <Button
                    type="button"
                    variant="ghost"
                    className="work-answer"
                    onClick={() => {
                      setAsked(true);
                      onAnswerNow();
                    }}
                  >
                    Write it now
                  </Button>
                )}
              </div>
            </>
          )}
        </CollapsibleContent>
      </Collapsible>
      {card && !planned && (
        <i
          className="research-bar"
          aria-hidden
          style={{ transform: `scaleX(${progress(info)})` }}
        />
      )}
      {!card &&
        (phone ? (
          wanted && (
            <Drawer open={open} onOpenChange={setOpen}>
              <DrawerContent
                className="drawer-sheet work-sheet"
                onCloseAutoFocus={focusBack(button)}
              >
                <SheetHead
                  onClose={() => setOpen(false)}
                  closeLabel="Close the details"
                >
                  <DrawerTitle>What it looked into</DrawerTitle>
                  <DrawerDescription className="sr-only">
                    {label}
                  </DrawerDescription>
                </SheetHead>
                <div className="work-sheet-body">{all}</div>
              </DrawerContent>
            </Drawer>
          )
        ) : (
          <Collapsible open={open}>
            <CollapsibleContent id={details} className="research-details">
              {all}
            </CollapsibleContent>
          </Collapsible>
        ))}
    </section>
  );
}
