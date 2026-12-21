/** Segmented choices with one pill that slides to the chosen option. Give the group
 * `data-segments` and `ref={segments}`: this keeps `--seg-x/y/w/h` on the group in step
 * with its chosen child (aria-pressed, aria-checked or data-state="checked"), and CSS
 * draws and springs the pill (premium.css, motion in motion.css). It watches only the
 * group itself, so a streaming answer elsewhere on the page costs nothing. Nothing
 * changes for screen readers or keyboards. */

const CHOSEN = [
  '[aria-pressed="true"]',
  '[aria-checked="true"]',
  '[data-state="checked"]',
]
  .map((selector) => `:scope > ${selector}`)
  .join(", ");

function place(group: HTMLElement) {
  const chosen = group.querySelector<HTMLElement>(CHOSEN);
  if (!chosen || chosen.offsetWidth === 0) {
    group.removeAttribute("data-seg-on");
    return;
  }
  group.style.setProperty("--seg-x", `${chosen.offsetLeft}px`);
  group.style.setProperty("--seg-y", `${chosen.offsetTop}px`);
  group.style.setProperty("--seg-w", `${chosen.offsetWidth}px`);
  group.style.setProperty("--seg-h", `${chosen.offsetHeight}px`);
  group.setAttribute("data-seg-on", "");
  // The first placement doesn't animate; later ones spring.
  if (!group.hasAttribute("data-seg-ready"))
    requestAnimationFrame(() => group.setAttribute("data-seg-ready", ""));
}

/** A ref callback (React 19 runs the returned cleanup when the group unmounts). */
export function segments(group: HTMLElement | null) {
  if (!group || typeof MutationObserver === "undefined") return;
  let frame = 0;
  const queue = () => {
    if (!frame)
      frame = requestAnimationFrame(() => {
        frame = 0;
        place(group);
      });
  };
  const changes = new MutationObserver(queue);
  changes.observe(group, {
    subtree: true,
    childList: true,
    attributes: true,
    attributeFilter: ["aria-pressed", "aria-checked", "data-state"],
  });
  const resize =
    typeof ResizeObserver === "undefined" ? null : new ResizeObserver(queue);
  resize?.observe(group);
  void document.fonts?.ready.then(queue);
  queue();
  return () => {
    changes.disconnect();
    resize?.disconnect();
    if (frame) cancelAnimationFrame(frame);
  };
}
