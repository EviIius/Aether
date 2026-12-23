import {
  createContext,
  useContext,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react";
import { ArrowUpRight, ChevronLeft, ChevronRight } from "lucide-react";
import { useReducedMotion } from "@/hooks/useReducedMotion";
import type { Source } from "@/lib/api";
import { excerpt } from "@/lib/citations";
import { openRecording } from "@/lib/files";
import { clock, momentOf, type Moment } from "@/lib/meetings";
import { sourceDate, sourceName, sourceTitle } from "@/lib/source-name";
import { SourceIcon } from "./SourceIcon";

export function sourcePages(source: Pick<Source, "page_start" | "page_end">) {
  if (source.page_start == null) return "";
  return `p. ${source.page_start}${source.page_end != null && source.page_end !== source.page_start ? `–${source.page_end}` : ""}`;
}

/** Where a source is from: its site and day, or the file's pages. */
export function SourceSite({ source }: { source: Source }) {
  const file = source.kind === "document";
  const facts = [
    file
      ? sourcePages(source) || "Your file"
      : source.kind === "recording"
        ? "Your recording"
        : sourceName(source),
    file ? "" : sourceDate(source.published_at),
    source.kind === "snippet" ? "search result" : "",
  ].filter(Boolean);
  return (
    <p className="source-site">
      <SourceIcon source={source} />
      <span>{facts.join(" · ")}</span>
    </p>
  );
}

/** Closes what a source is shown in, once its recording opens in the reader. */
export const LeaveSources = createContext<() => void>(() => {});

/** A way into a recording, at a moment: in the reader, beside the answer. */
export function RecordingLink({
  source,
  moment,
  className,
  children,
}: {
  source: Source;
  moment?: Moment | null;
  className?: string;
  children: ReactNode;
}) {
  const at = moment ? `?t=${Math.floor(moment.at)}` : "";
  const leave = useContext(LeaveSources);
  return (
    <a
      href={source.url + at}
      className={className}
      onClick={(event) => {
        if (event.metaKey || event.ctrlKey || event.shiftKey) return;
        event.preventDefault();
        leave();
        void openRecording(
          source.document_id ?? "",
          source.title,
          moment ?? undefined,
        );
      }}
    >
      {children}
    </a>
  );
}

function SourceCard({
  source: original,
  sentence,
  hidden,
}: {
  source: Source;
  sentence: string;
  hidden: boolean;
}) {
  const { source, text, moment } = useMemo(() => {
    if (original.kind === "recording") {
      const { text, moment } = momentOf(original, sentence);
      return { source: original, text, moment };
    }
    const { passage, text } = excerpt(original, sentence);
    // A file opens at the page the sentence rests on.
    const source =
      original.kind === "document" && passage?.page_start != null
        ? {
            ...original,
            page_start: passage.page_start,
            page_end: passage.page_end,
            url:
              original.url &&
              `${original.url.split("#")[0]}#page=${passage.page_start}`,
          }
        : original;
    return { source, text, moment: null };
  }, [original, sentence]);
  return (
    <article className="source-card" inert={hidden}>
      <SourceSite source={source} />
      <h3 className="source-title">{sourceTitle(source)}</h3>
      {text && text !== source.title && (
        <p className="source-passage source-excerpt">{text}</p>
      )}
      {source.kind === "recording" && source.url ? (
        <RecordingLink source={source} moment={moment} className="source-open">
          {moment ? `Open at ${clock(moment.at)}` : "Open the recording"}
          <ArrowUpRight aria-hidden />
        </RecordingLink>
      ) : source.url ? (
        <a
          className="source-open"
          href={source.url}
          target="_blank"
          rel="noopener noreferrer"
        >
          {source.kind === "document" ? "Open file" : "Open page"}
          <ArrowUpRight aria-hidden />
        </a>
      ) : (
        <p className="source-gone">
          {source.kind === "recording"
            ? "The recording was deleted. What the answer used of it is still here."
            : "Original file removed. Saved passages remain available."}
        </p>
      )}
    </article>
  );
}

/** What a sentence rests on, one source at a time: swipe on a phone, arrows on a
 * computer. */
export function SourceCards({
  sources,
  sentence,
}: {
  sources: Source[];
  sentence: string;
}) {
  const row = useRef<HTMLDivElement>(null);
  const still = useReducedMotion();
  const [at, setAt] = useState(0);
  const go = (index: number) => {
    const card = row.current?.children[index] as HTMLElement | undefined;
    row.current?.scrollTo({
      left: (card?.offsetLeft ?? 0) - row.current.offsetLeft,
      behavior: still ? "instant" : "smooth",
    });
    setAt(index);
  };
  const several = sources.length > 1;
  return (
    <div className="source-cards" data-several={several || undefined}>
      {several && (
        <div className="source-pager">
          <button
            type="button"
            aria-label="Previous source"
            disabled={at === 0}
            onClick={() => go(at - 1)}
          >
            <ChevronLeft aria-hidden />
          </button>
          <span aria-live="polite">
            {at + 1} of {sources.length}
          </span>
          <button
            type="button"
            aria-label="Next source"
            disabled={at === sources.length - 1}
            onClick={() => go(at + 1)}
          >
            <ChevronRight aria-hidden />
          </button>
        </div>
      )}
      <div
        ref={row}
        className="source-row"
        onScroll={(event) => {
          const { scrollLeft, scrollWidth, clientWidth } = event.currentTarget;
          const range = scrollWidth - clientWidth;
          if (range > 0)
            setAt(Math.round((scrollLeft / range) * (sources.length - 1)));
        }}
      >
        {sources.map((source, index) => (
          <SourceCard
            key={source.n}
            source={source}
            sentence={sentence}
            hidden={index !== at}
          />
        ))}
      </div>
    </div>
  );
}
