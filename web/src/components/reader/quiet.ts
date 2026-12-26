/** For so long a click may still come, in milliseconds. */
const LATE = 400;

/** What was held and is let go of isn't clicked by that, and neither is what lies under it: after a
 * finger the browser tells what a mouse would have done, too. */
export function noClick() {
  const over = new AbortController();
  const how = { signal: over.signal, capture: true };
  const stop = (event: MouseEvent) => {
    // One of the keys is meant.
    if (event.type === "click" && !event.detail) return;
    event.preventDefault();
    event.stopPropagation();
    if (event.type === "click") over.abort();
  };
  for (const type of ["mousedown", "mouseup", "click"] as const)
    addEventListener(type, stop, how);
  // The next press is its own.
  addEventListener("pointerdown", () => over.abort(), how);
  setTimeout(() => over.abort(), LATE);
}
