const HANDS = ["wheel", "touchstart", "pointerdown", "keydown"] as const;

const still = () =>
  document.hidden ||
  document.documentElement.dataset.reduceMotion === "always" ||
  matchMedia("(prefers-reduced-motion: reduce)").matches;

/** Scrolls to a place that may still be moving (an answer that grows), quickly at first and
 * softly at the end. The reader's own hand stops it. Returns a way to stop it. */
export function glideTo(
  view: HTMLElement,
  where: () => number,
  done: () => void,
): () => void {
  const from = view.scrollTop;
  const way = Math.abs(where() - from);
  if (way < 2 || still()) {
    view.scrollTop = where();
    done();
    return () => {};
  }
  const lasts = Math.min(440, 260 + way * 0.25);
  let began = 0;
  let frame = 0;
  const stop = () => {
    cancelAnimationFrame(frame);
    for (const hand of HANDS) view.removeEventListener(hand, end);
  };
  const end = () => {
    stop();
    done();
  };
  const step = (now: number) => {
    began ||= now;
    const t = Math.min(1, (now - began) / lasts);
    view.scrollTop = from + (where() - from) * (1 - (1 - t) ** 4);
    if (t < 1) frame = requestAnimationFrame(step);
    else end();
  };
  for (const hand of HANDS)
    view.addEventListener(hand, end, { passive: true, once: true });
  frame = requestAnimationFrame(step);
  return stop;
}

/** Under a finished answer something came that asks for his hand, partly below the edge. It
 * glides into sight if the answer's first words stay there; he may still be reading them. */
export function bringInSight(card: HTMLElement) {
  const view = card.closest<HTMLElement>(".thread-scroll");
  const answer = card.closest<HTMLElement>(".answer-flow");
  if (!view || !answer) return;
  const seen = view.getBoundingClientRect();
  const past = card.getBoundingClientRect().bottom + 20 - seen.bottom;
  if (past <= 0 || past > answer.getBoundingClientRect().top - seen.top) return;
  const to = view.scrollTop + past;
  glideTo(
    view,
    () => to,
    () => {},
  );
}
