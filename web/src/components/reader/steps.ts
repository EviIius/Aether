import { useEffect, type RefObject } from "react";
import { rangeIn } from "./lines";

/** So long without a letter, and an undo takes back only what comes after. */
const PAUSE = 900;

/** Has an undo take back what was typed a paragraph at a time, or since the last pause. Left to
 * itself, a browser takes back everything since the last click at once. */
export function useSteps(root: RefObject<HTMLElement | null>) {
  useEffect(() => {
    const element = root.current;
    if (!element) return;
    let pause = 0;
    const end = () => {
      const at = rangeIn(element);
      // Where it is already: that ends what's undone together, and nothing else.
      if (at?.collapsed)
        getSelection()!.collapse(at.startContainer, at.startOffset);
    };
    const typed = (event: Event) => {
      clearTimeout(pause);
      const { inputType, isComposing } = event as InputEvent;
      if (isComposing) return;
      if (inputType === "insertParagraph") end();
      else if (inputType === "insertText")
        pause = window.setTimeout(end, PAUSE);
    };
    element.addEventListener("input", typed);
    return () => {
      clearTimeout(pause);
      element.removeEventListener("input", typed);
    };
  }, [root]);
}
