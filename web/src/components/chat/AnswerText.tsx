import { lazy, Suspense, useState, type ReactNode } from "react";
import { Guard } from "@/components/app/Guard";

type Formatter = typeof import("./Markdown").default;
let ready: Formatter | undefined;
/** Fetch the formatter ahead of the first answer: it's a large part of the app's code. */
export const loadMarkdown = () =>
  import("./Markdown").then((module) => {
    ready = module.default;
    return module;
  });
const Later = lazy(loadMarkdown);

/** An answer's text, formatted. Once the formatter is here, it's there with the first word:
 * a lazy component would still show its placeholder for a moment the first time. */
export function AnswerText({
  fallback,
  ...text
}: Parameters<Formatter>[0] & { fallback: ReactNode }) {
  // What it began with it keeps: another component would start the text over.
  const [Text] = useState(() => ready ?? Later);
  return (
    // An answer that can't be formatted is still there to read, and tried once more whole.
    <Guard
      of={text.streaming}
      fallback={<p className="break-words whitespace-pre-wrap">{text.text}</p>}
    >
      <Suspense fallback={fallback}>
        <Text {...text} />
      </Suspense>
    </Guard>
  );
}
