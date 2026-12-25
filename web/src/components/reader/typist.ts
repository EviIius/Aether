import type { Dressing } from "./dressing";
import { typedLink } from "./links";
import { reshape } from "./shape";

/** What a letter makes of those before the caret, once it's typed: a list, a line. */
type Makes<L> = (text: HTMLElement, looks: L) => (() => void) | null;

/** Sees to what's about to be typed into a text, or taken out of it. `signs` are what a space or
 * Enter makes of what was typed before; either makes a link of an address, too. */
export function typist<L extends Dressing>({
  whole,
  typed,
  signs,
}: {
  whole: (type: string, work: () => void) => void;
  typed: () => void;
  signs: { insertText?: Makes<L>; insertParagraph?: Makes<L> };
}) {
  let within = false;
  return (event: InputEvent, text: HTMLElement, looks: L) => {
    if (event.isComposing) return;
    const { inputType: type, data } = event;
    const makes = signs[type as keyof typeof signs];
    const sign =
      !within &&
      (type === "insertText" || type === "insertParagraph") &&
      (data ?? " ") === " " &&
      (makes?.(text, looks) ?? typedLink(text, looks));
    if (sign) {
      // First what's typed is there. Then it's a list, a line across the page or a link, and that
      // can be taken back by itself.
      event.preventDefault();
      within = true;
      whole(type, () => document.execCommand(type, false, data ?? undefined));
      within = false;
      whole("format", sign);
      return typed();
    }
    whole(type, () => {
      if (!reshape(event, text, looks)) return;
      event.preventDefault();
      typed();
    });
  };
}
