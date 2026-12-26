import { useEffect, useId, useState, type ReactNode } from "react";
import { ChevronRight, TriangleAlert } from "lucide-react";
import { Collapsible, CollapsibleContent } from "@/components/ui/collapsible";
import type {
  FormDraft,
  MemoryItem,
  Message,
  PageDraft,
  Source,
  WebRead,
} from "@/lib/api";
import { revealBrowser } from "@/lib/browser";
import { sketches, writesSlides } from "@/lib/deck";
import { draftedChanges, type FileDraft } from "@/lib/file-drafts";
import { researchNow, type ResearchChange } from "@/lib/research";
import { workingPhase, type SearchStep } from "@/lib/status-words";
import { answerBlocks, type WorkItem } from "@/lib/work";
import { AnswerText } from "./AnswerText";
import { AtelierMark } from "./AtelierMark";
import { FileDrafts } from "./FileDrafts";
import { FormDrafts, drafted } from "./FormDrafts";
import { MemoryApproval, suggestions } from "./MemoryApproval";
import { PageDrafts, draftedPage } from "./PageDrafts";
import { Research } from "./Research";
import { WorkGroup, WorkLabel } from "./WorkGroup";

/** What the reader should know before the answer: a search that didn't work, a chat whose
 * recording keeps it off the web. */
/** Whether web search stayed off for an answer because its chat has a recording. */
export const searchBlocked = (message: Message) =>
  message.web?.notice?.code === "search_blocked_recording";

function noticeFor(message: Message): { text: string; retry?: string } | null {
  const library = message.library?.notice;
  if (library)
    return library.code === "library_empty"
      ? {
          text: "No ready files in this scope. This answer uses the model's own knowledge.",
          retry: "Retry with Library",
        }
      : library.code === "uncited"
        ? null
        : {
            text: `Couldn't search your files (${library.message}). This answer uses the model's own knowledge.`,
            retry: "Retry with Library",
          };
  const web = message.web?.notice;
  if (!web || web.code === "uncited") return null;
  if (searchBlocked(message))
    return {
      text: "Web search is off in chats with a recording, so nothing from it leaves this Mac.",
    };
  const texts: Record<string, string> = {
    search_failed: `Web search failed (${web.message}). This answer uses the model's own knowledge.`,
    search_no_results: `The web search found nothing for “${web.message}”. This answer uses the model's own knowledge.`,
    pages_unreadable: `Couldn't read any of the search results (${web.message}). This answer uses the model's own knowledge.`,
  };
  return { text: texts[web.code] ?? web.message, retry: "Retry with search" };
}

export function AnswerNotice({
  message,
  onRetry,
}: {
  message: Message;
  onRetry: () => void;
}) {
  const notice = noticeFor(message);
  if (!notice) return null;
  return (
    <div className="answer-notice" role="status">
      {notice.retry && <TriangleAlert aria-hidden />}
      <p>
        {notice.text}
        {notice.retry && (
          <>
            {" "}
            <button type="button" onClick={onRetry}>
              {notice.retry}
            </button>
          </>
        )}
      </p>
    </div>
  );
}

/** Answers that already brought the browser up once; closing it keeps it closed. */
const shown = new Set<string>();
/** While the model opens or reads a page, show it beside the chat (on a computer). */
function usePageBeside(message: Message) {
  const onPage =
    message.status === "streaming" &&
    !!message.agent?.steps?.some(
      (step) =>
        step.status === "running" &&
        ["open_page", "page_fields", "look_at_page", "scroll_page"].includes(
          step.tool,
        ),
    );
  useEffect(() => {
    if (onPage && !shown.has(message.id)) {
      shown.add(message.id);
      revealBrowser();
    }
  }, [onPage, message.id]);
}

/** Its words, once what draws them is here. */
function Answer(props: {
  text: string;
  sources?: Source[];
  streaming: boolean;
  changeable?: boolean;
}) {
  return (
    <AnswerText
      {...props}
      fallback={
        <div
          role="status"
          aria-label="Loading formatted answer"
          className="space-y-3 py-3"
        >
          <div className="skeleton h-4 w-4/5" />
          <div className="skeleton h-4 w-3/5" />
        </div>
      }
    />
  );
}

/** The words of a presentation. Its slides show them (Deck.tsx), so one line says which one is
 * being written, and a tap shows them all as they were. */
function SlideWords({
  text,
  live,
  children,
}: {
  text: string;
  live: boolean;
  children: ReactNode;
}) {
  const [open, setOpen] = useState(false);
  const words = useId();
  // A title is said once it's written to its end.
  const written = live ? sketches(text.slice(0, text.lastIndexOf("\n"))) : [];
  const now = `Writing slide ${Math.max(1, written.length)}`;
  const label = !live
    ? "Wrote the slides"
    : [now, written.at(-1)?.title].filter(Boolean).join(": ");
  return (
    <Collapsible
      open={open}
      className="work-group"
      data-slot="slide-words"
      data-live={live || undefined}
    >
      <span role="status" className="sr-only">
        {live ? now : ""}
      </span>
      <div className="work-line">
        <button
          type="button"
          className="work-toggle"
          aria-expanded={open}
          aria-controls={open ? words : undefined}
          onClick={() => setOpen(!open)}
        >
          <span className="work-mark" data-on={live || undefined} aria-hidden>
            {live && <AtelierMark think />}
          </span>
          <WorkLabel text={label} live={live} />
          <ChevronRight className="work-chevron" aria-hidden />
        </button>
      </div>
      <CollapsibleContent id={words} className="slide-words">
        {children}
      </CollapsibleContent>
    </Collapsible>
  );
}

const stepsOf = (items: WorkItem[]) =>
  items.flatMap((item) => (item.kind === "step" ? [item.step] : []));

/** An answer in the order it came about: its paragraphs, and between them one line for each
 * stretch of thinking and steps. */
export function AnswerFlow({
  message,
  sources,
  reads,
  stage,
  steps,
  position,
  noticed = false,
  onRetry,
  onStop,
  onAnswerNow,
  onPlan,
  memories,
  forms,
  pages,
  edits,
}: {
  message: Message;
  sources?: Source[];
  reads?: WebRead[];
  /** What a running answer waits for, and its search so far (stores/runs). */
  stage?: string;
  steps?: SearchStep[];
  position?: number;
  /** Its notice was shown over an earlier answer of the chat. */
  noticed?: boolean;
  /** Ask again, and search this time. */
  onRetry: () => void;
  onStop?: () => void;
  onAnswerNow?: () => void;
  /** Change a research plan that waits, or start it. */
  onPlan?: (change: ResearchChange) => Promise<unknown>;
  /** Only for /design: what waits for the user, instead of asking the server. */
  memories?: MemoryItem[];
  forms?: FormDraft[];
  pages?: PageDraft[];
  edits?: FileDraft[];
}) {
  usePageBeside(message);
  const streaming = message.status === "streaming";
  if (message.research)
    return (
      <div className="answer-flow" data-testid="research">
        <Research
          message={message}
          info={message.research}
          sources={sources}
          phase={workingPhase(message, stage, steps, position)}
          onPlan={onPlan}
          onAnswerNow={onAnswerNow}
          onStop={onStop}
        />
        {message.content.trim() && (
          <Answer
            text={message.content}
            sources={sources}
            streaming={streaming}
          />
        )}
        {streaming &&
          message.content.trim() &&
          (message.research.state === "proving" ? (
            <div className="work-line research-proving" aria-hidden>
              <span className="work-mark" data-on>
                <AtelierMark think />
              </span>
              <WorkLabel text={researchNow(message.research)} live />
            </div>
          ) : (
            <div className="writing-mark" data-slot="writing" aria-hidden>
              <AtelierMark think />
            </div>
          ))}
      </div>
    );
  const blocks = answerBlocks(message, reads);
  const last = blocks.at(-1);
  const slides =
    writesSlides(message) &&
    blocks.filter((block) => block.kind === "text").at(-1);
  // What it drafted waits for him on cards under the answer.
  const made = message.agent?.steps ?? [];
  const filled = drafted(made);
  const typed = draftedPage(made);
  const changed = draftedChanges(made);
  const kind = message.agent
    ? "agent-activity"
    : message.library
      ? "library-activity"
      : message.web || steps?.length || stage === "search"
        ? "search-activity"
        : undefined;
  return (
    <div className="answer-flow">
      {!noticed && <AnswerNotice message={message} onRetry={onRetry} />}
      {blocks.map((block) => {
        if (block.kind === "text") {
          const live = streaming && block === last;
          const answer = (
            <Answer
              key={block.key}
              text={block.text}
              sources={sources}
              streaming={live}
              changeable={!!message.document}
            />
          );
          return block !== slides ? (
            answer
          ) : (
            <SlideWords key={block.key} text={block.text} live={live}>
              {answer}
            </SlideWords>
          );
        }
        const made = stepsOf(block.items);
        const remembered = suggestions(made);
        return (
          <div key={block.key} data-testid={kind}>
            <WorkGroup
              id={message.id}
              items={block.items}
              live={block.live}
              phase={
                block.live
                  ? workingPhase(message, stage, steps, position)
                  : undefined
              }
              began={Date.parse(message.created_at)}
              thinkingFrom={
                message.stats?.ttft_ms != null && !message.agent?.steps?.length
                  ? Date.parse(message.created_at) + message.stats.ttft_ms
                  : undefined
              }
              sources={sources}
              onStop={onStop}
              onAnswerNow={
                block.live &&
                made.length &&
                !message.agent?.answered_early &&
                // A watch's look and the brief have nothing to cut short.
                !message.watch &&
                !message.brief
                  ? onAnswerNow
                  : undefined
              }
            />
            {remembered.length > 0 && (
              <MemoryApproval steps={remembered} preview={memories} />
            )}
          </div>
        );
      })}
      {!streaming &&
        (message.library ?? message.web)?.notice?.code === "uncited" && (
          <p className="answer-uncited">
            This answer doesn't cite specific sources.
          </p>
        )}
      {/* Still writing: the mark keeps moving under the words. */}
      {streaming && last?.kind === "text" && !slides && (
        <div className="writing-mark" data-slot="writing" aria-hidden>
          <AtelierMark think />
        </div>
      )}
      {filled > 0 && (
        <FormDrafts
          messageId={message.id}
          made={filled}
          live={streaming}
          preview={forms}
        />
      )}
      {typed > 0 && (
        <PageDrafts
          messageId={message.id}
          made={typed}
          live={streaming}
          preview={pages}
        />
      )}
      {changed > 0 && (
        <FileDrafts
          messageId={message.id}
          made={changed}
          live={streaming}
          preview={edits}
        />
      )}
    </div>
  );
}
