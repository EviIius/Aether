import { useEffect, useMemo, useRef } from "react";
import { useReducedMotion } from "@/hooks/useReducedMotion";
import type { TalkShown } from "./words";

/** What was said, large: his words as in the chat, and Aether's as they're spoken. The words
 * that were heard are bright, and the line that's spoken stays in the middle. */
export function Captions({
  said,
  told,
  place,
}: Pick<TalkShown, "said" | "told" | "place">) {
  const box = useRef<HTMLDivElement>(null);
  const still = useReducedMotion();
  const paragraphs = useMemo(() => {
    const found: { words: string[]; index: number }[][] = [];
    told.forEach((one, index) => {
      const sentence = { words: one.text.split(" "), index };
      if (index && told[index - 1]!.part === one.part)
        found.at(-1)!.push(sentence);
      else found.push([sentence]);
    });
    return found;
  }, [told]);

  // Follows the voice, word by word, without rendering anything again.
  const latest = useRef(place);
  latest.current = place;
  useEffect(() => {
    const element = box.current;
    if (!element || !told.length) return;
    let frame = 0;
    let shown = -1;
    const follow = () => {
      frame = requestAnimationFrame(follow);
      const at = latest.current();
      if (!at) return;
      const sentence = element.querySelector<HTMLElement>(
        `[data-sentence="${at.sentence}"]`,
      );
      if (!sentence) return;
      if (at.sentence !== shown) {
        // Whatever comes before it has been heard.
        for (const word of element.querySelectorAll<HTMLElement>(
          ".convo-word:not([data-heard])",
        )) {
          const of = Number(word.parentElement!.dataset.sentence);
          if (of < at.sentence) word.dataset.heard = "";
        }
        shown = at.sentence;
        element.scrollTo({
          top:
            sentence.offsetTop +
            sentence.offsetHeight / 2 -
            element.clientHeight * 0.5,
          behavior: still ? "auto" : "smooth",
        });
      }
      const words = sentence.children as HTMLCollectionOf<HTMLElement>;
      let left = at.share * (sentence.textContent?.length ?? 0) + 1;
      for (const word of words) {
        if (left <= 0) break;
        if (word.dataset.heard === undefined) word.dataset.heard = "";
        left -= word.textContent!.length;
      }
    };
    frame = requestAnimationFrame(follow);
    return () => cancelAnimationFrame(frame);
  }, [told, still]);

  return (
    <div
      className="convo-captions"
      ref={box}
      role="region"
      aria-label="What was said"
      tabIndex={0}
    >
      {said && (
        <p className="convo-said" key={said}>
          {said}
        </p>
      )}
      {paragraphs.map((sentences) => (
        <p className="convo-told" key={`${said}${sentences[0]!.index}`}>
          {sentences.map(({ words, index }) => (
            <span data-sentence={index} key={index}>
              {words.map((word, n) => (
                <span className="convo-word" key={n}>
                  {word}{" "}
                </span>
              ))}
            </span>
          ))}
        </p>
      ))}
    </div>
  );
}
