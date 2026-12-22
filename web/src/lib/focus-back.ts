import type { RefObject } from "react";

/** For a sheet's `onCloseAutoFocus`: these sheets open from a plain button, so focus goes
 * back to it by hand. If closing already moved the focus somewhere (the message box, say),
 * it stays there. */
export function focusBack(ref: RefObject<HTMLElement | null>) {
  return (event: Event) => {
    event.preventDefault();
    const at = document.activeElement;
    if (!at || at === document.body)
      ref.current?.focus({ preventScroll: true });
  };
}
