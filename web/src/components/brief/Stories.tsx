import { useState, type CSSProperties } from "react";
import { ArrowUpRight, Check, ChevronDown, CircleAlert } from "lucide-react";
import {
  Collapsible,
  CollapsibleContent,
  CollapsibleTrigger,
} from "@/components/ui/collapsible";
import { AnswerText } from "@/components/chat/AnswerText";
import { VoiceBars } from "@/components/speech/ListenButton";
import type { AgentStep, Source } from "@/lib/api";
import type { BriefSection } from "@/lib/brief";

/** An item's place in the card's entrance (motion.css). */
export const turn = (n: number) => ({ "--turn": n }) as CSSProperties;

/** One topic: its first headline, and on a tap every story with its sources, in place. */
export function Topic({
  section,
  sources,
  streaming = false,
  spoken = false,
  initial = false,
  turn: place = 0,
  onAsk,
}: {
  section: BriefSection;
  sources: Source[];
  streaming?: boolean;
  /** It's being read aloud. */
  spoken?: boolean;
  initial?: boolean;
  turn?: number;
  /** Ask more about one story. */
  onAsk?: (headline: string) => Promise<unknown>;
}) {
  const [open, setOpen] = useState(initial);
  const [asking, setAsking] = useState("");
  const { items, topic } = section;
  const more = items.length - 1;
  return (
    <Collapsible asChild open={open} onOpenChange={setOpen}>
      <li
        className="topic-row"
        data-open={open || undefined}
        data-speaking={spoken || undefined}
        style={turn(place)}
      >
        <h3>
          <CollapsibleTrigger className="topic-open">
            <span className="topic-name">
              {topic}
              {spoken && <VoiceBars live />}
            </span>
            {/* Open, the first story says it itself. */}
            <span className="topic-headline" aria-hidden={open}>
              <span>{items[0]?.headline}</span>
            </span>
            <span className="topic-more">
              {more > 0 && <small>+{more}</small>}
              <ChevronDown aria-hidden />
            </span>
          </CollapsibleTrigger>
        </h3>
        <CollapsibleContent>
          <div className="topic-stories">
            {items.map((item, index) => (
              <article key={index}>
                <h4>{item.headline}</h4>
                {item.text && (
                  <AnswerText
                    text={item.text}
                    sources={sources}
                    streaming={streaming && index === items.length - 1}
                    fallback={<div className="skeleton h-12" />}
                  />
                )}
                {onAsk && (
                  <button
                    type="button"
                    className="story-ask"
                    disabled={!!asking}
                    onClick={() => {
                      setAsking(item.headline);
                      void onAsk(item.headline).then(() => setAsking(""));
                    }}
                  >
                    Tell me more
                    <ArrowUpRight aria-hidden />
                  </button>
                )}
              </article>
            ))}
          </div>
        </CollapsibleContent>
      </li>
    </Collapsible>
  );
}

/** A topic that's still being looked up: what's happening, then what was found. */
export function TopicStep({
  topic,
  step,
}: {
  topic: string;
  step?: AgentStep;
}) {
  const state = step?.status ?? "waiting";
  return (
    <li className="topic-row" data-state={state}>
      <div className="topic-open">
        <span className="topic-name">{topic}</span>
        <span className="topic-headline">
          {state === "done" ? (
            <span className="topic-found">
              <Check aria-hidden />
              {step?.result || "Read"}
            </span>
          ) : state === "failed" ? (
            <span className="topic-found">
              <CircleAlert aria-hidden />
              Couldn't look this up
            </span>
          ) : (
            <span className="topic-looking">Reading the news</span>
          )}
        </span>
      </div>
    </li>
  );
}
