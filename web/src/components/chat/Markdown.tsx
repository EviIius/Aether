import { Check, Copy } from "lucide-react";
import { useEffect, useMemo, useRef } from "react";
import { useReducedMotion } from "@/hooks/useReducedMotion";
import { defaultRehypePlugins, Streamdown } from "streamdown";
import { createCodePlugin } from "@streamdown/code";
import { math } from "@streamdown/math";
import "katex/dist/katex.min.css";
import "streamdown/styles.css";
import { useChangedLines } from "@/hooks/useChangedLines";
import { useCopyFeedback } from "@/hooks/useCopyFeedback";
import type { Source } from "@/lib/api";
import { rehypeCallouts } from "@/lib/callouts";
import { renderCitations } from "@/lib/citations";
import { rehypeCitedSentences } from "@/lib/cited-sentences";
import { CitationPill } from "./CitationPill";
import { FlowBlock, FlowNumbers, flowSources } from "./FlowFigure";
const code = createCodePlugin({
  themes: ["github-light-default", "github-dark-default"],
});
// Streamdown's own plugins (sanitizing first), then ours, so what they add survives.
const rehypePlugins = [
  ...Object.values(defaultRehypePlugins),
  rehypeCallouts,
  rehypeCitedSentences,
];
const renderers = [{ language: ["flow"], component: FlowBlock }];
export default function Markdown({
  text,
  streaming = false,
  changeable = false,
  sources,
  copyFeedbackRole = "status",
}: {
  text: string;
  streaming?: boolean;
  /** Notes or a document: the lines he changes light up. */
  changeable?: boolean;
  sources?: Source[];
  copyFeedbackRole?: "status" | "none";
}) {
  const feedback = useCopyFeedback();
  const reduceMotion = useReducedMotion();
  const container = useRef<HTMLDivElement>(null);
  const known = useMemo(
    () => sources?.length && new Set(sources.map((source) => source.n)),
    [sources],
  );
  const rendered = known ? renderCitations(text, known, streaming) : text;
  const figures = flowSources(text);
  const numberOf = (source: string) => figures.indexOf(source) + 1;
  useChangedLines(container, text, streaming || !changeable);
  useEffect(() => {
    const root = container.current;
    if (!root) return;
    const makeScrollableFocusable = () => {
      // Each scrolling table or code block is a named, focusable region; with more than
      // one, they're numbered so every region's name is its own.
      const name = (element: HTMLElement, label: string) => {
        element.tabIndex = 0;
        element.setAttribute("role", "region");
        if (element.getAttribute("aria-label") !== label)
          element.setAttribute("aria-label", label);
      };
      const tables = [
        ...root.querySelectorAll<HTMLElement>(
          '[data-streamdown="table-wrapper"]',
        ),
      ];
      tables.forEach((wrapper, index) => {
        const label =
          tables.length > 1 ? `Answer table ${index + 1}` : "Answer table";
        const scroller = wrapper.querySelector<HTMLElement>(
          ":scope > div:has(> table)",
        );
        if (scroller) {
          name(scroller, label);
          wrapper.removeAttribute("tabindex");
          wrapper.removeAttribute("role");
          wrapper.removeAttribute("aria-label");
        } else name(wrapper, label);
      });
      const code = [
        ...root.querySelectorAll<HTMLElement>(
          '[data-streamdown="code-block-body"]',
        ),
      ];
      code.forEach((element, index) =>
        name(
          element,
          code.length > 1 ? `Code example ${index + 1}` : "Code example",
        ),
      );
    };
    // A table's right edge fades while there's more of it to the right, and only then.
    const watched = new Set<HTMLElement>();
    const fade = (scroller: HTMLElement) =>
      scroller.parentElement?.toggleAttribute(
        "data-more",
        scroller.scrollWidth - scroller.clientWidth - scroller.scrollLeft > 2,
      );
    const scrolled = (event: Event) => fade(event.currentTarget as HTMLElement);
    const sizes = new ResizeObserver(() => watched.forEach(fade));
    const watchTables = () => {
      for (const scroller of root.querySelectorAll<HTMLElement>(
        '[data-streamdown="table-wrapper"] > div:has(> table)',
      )) {
        if (watched.has(scroller)) continue;
        watched.add(scroller);
        scroller.addEventListener("scroll", scrolled, { passive: true });
        sizes.observe(scroller);
      }
      watched.forEach(fade);
    };
    const update = () => {
      makeScrollableFocusable();
      watchTables();
    };
    update();
    const observer = new MutationObserver(update);
    observer.observe(root, { childList: true, subtree: true });
    return () => {
      observer.disconnect();
      sizes.disconnect();
      watched.forEach((scroller) =>
        scroller.removeEventListener("scroll", scrolled),
      );
    };
  }, []);
  return (
    <div
      ref={container}
      data-streaming={streaming || undefined}
      data-code-copied={feedback.copied || undefined}
      className="min-w-0"
    >
      <span role={copyFeedbackRole} aria-live="polite" className="sr-only">
        {feedback.failed ? "Couldn't copy. Try again." : ""}
      </span>
      <FlowNumbers.Provider value={numberOf}>
        <Streamdown
          className="prose-answer"
          skipHtml
          remarkRehypeOptions={{ allowDangerousHtml: false }}
          rehypePlugins={rehypePlugins}
          plugins={{ code, math, renderers }}
          shikiTheme={["github-light-default", "github-dark-default"]}
          parseIncompleteMarkdown={streaming}
          isAnimating={streaming}
          animated={
            streaming && !reduceMotion
              ? {
                  animation: "fadeIn",
                  duration: 200,
                  easing: "ease-out",
                  sep: "word",
                }
              : false
          }
          icons={{
            CheckIcon: () =>
              feedback.copied ? (
                <Check
                  data-slot="copy-check"
                  aria-hidden="true"
                  className="size-3.5"
                />
              ) : (
                <Copy aria-hidden="true" className="size-3.5" />
              ),
          }}
          codeBlockMaxHeight={480}
          controls={{
            code: { copy: { onCopy: feedback.confirm }, download: false },
            table: false,
          }}
          components={{
            a: ({ href, children, ...props }) => {
              if (href?.startsWith("#cite-") && sources) {
                const selected = href
                  .slice(6)
                  .split("-")
                  .map(Number)
                  .map((n) => sources.find((s) => s.n === n))
                  .filter((s): s is Source => !!s);
                const told = props as Record<string, unknown>;
                return (
                  <CitationPill
                    sources={selected}
                    sentence={String(told["data-sentence"] ?? "")}
                    small={"data-cell" in told}
                  />
                );
              }
              return (
                <a href={href} target="_blank" rel="noopener noreferrer">
                  {children}
                </a>
              );
            },
            img: ({ src, alt }) => (
              <a
                href={typeof src === "string" ? src : undefined}
                target="_blank"
                rel="noopener noreferrer"
              >
                {alt || "View image"} ↗
              </a>
            ),
          }}
        >
          {rendered}
        </Streamdown>
      </FlowNumbers.Provider>
    </div>
  );
}
