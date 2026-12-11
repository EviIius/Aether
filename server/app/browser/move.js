// Runs in a web page: the model's scroll. Up or down most of a screen, or to the top or the
// bottom; when the page itself doesn't move, the biggest box of its own that scrolls does.
(direction) => {
  const step = Math.round(window.innerHeight * 0.85);
  const go = (target) => {
    if (direction === "top") target.scrollTo({ top: 0, behavior: "instant" });
    else if (direction === "bottom")
      target.scrollTo({ top: target.scrollHeight || 1e9, behavior: "instant" });
    else target.scrollBy({ top: direction === "up" ? -step : step, behavior: "instant" });
  };
  const before = window.scrollY;
  go(window);
  if (window.scrollY !== before) return { moved: true };
  let best = null;
  let area = 0;
  for (const el of document.querySelectorAll("body *")) {
    if (el.scrollHeight <= el.clientHeight + 1) continue;
    const style = getComputedStyle(el);
    if (!/(auto|scroll|overlay)/.test(style.overflowY)) continue;
    const box = el.getBoundingClientRect();
    if (box.width * box.height > area) {
      area = box.width * box.height;
      best = el;
    }
  }
  if (!best) return { moved: false };
  const top = best.scrollTop;
  go(best);
  return { moved: best.scrollTop !== top };
}
