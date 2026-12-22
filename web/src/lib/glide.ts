import { flushSync } from "react-dom";

let latest: ViewTransition | undefined;

const still = () =>
  document.documentElement.dataset.reduceMotion === "always" ||
  matchMedia("(prefers-reduced-motion: reduce)").matches;

/** Make a change and let whatever has a `view-transition-name` glide to its new place. A
 * plain change where the browser can't, with reduced motion, and under an open sheet or
 * dialog, which would freeze halfway out. */
export function glide(change: () => void) {
  if (
    typeof document.startViewTransition !== "function" ||
    still() ||
    document.hidden ||
    document.querySelector(
      '[data-slot="drawer-content"], [data-slot="dialog-content"]',
    )
  ) {
    change();
    return;
  }
  const root = document.documentElement;
  root.dataset.glide = "";
  const transition = document.startViewTransition(() => flushSync(change));
  latest = transition;
  // Skipped by the next one, or by a tab that goes to the back: the change is made all the same.
  transition.ready.catch(() => {});
  void transition.finished
    .catch(() => {})
    .then(() => {
      if (latest === transition) delete root.dataset.glide;
    });
}
