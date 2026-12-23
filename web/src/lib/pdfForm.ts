/** A field Aether put on the lines of a printed form, by its name: "p1_24_l3" has three. */
const RULED = /_l(\d+)$/;

/** Text stands about this far above its line, and that far below the middle of a line of
 * text, as shares of the letters' size. */
const ABOVE = 0.3;
const BELOW_MIDDLE = 0.35;

/** The space over the text and between its lines, in letter sizes, so that what's typed
 * stands on `lines` printed lines in a field `tall` letter sizes high. */
export function lineSpacing(tall: number, lines: number) {
  const pitch = tall / lines;
  const over = Math.max(0, pitch / 2 - ABOVE - BELOW_MIDDLE);
  return { over, line: pitch - over / lines };
}

/** On a printed form, text goes on the lines that are there. pdf.js spaces it by the letters.
 * Both values scale with the letters, so they hold at every zoom. */
export function spaceLines(page: HTMLElement) {
  for (const area of page.querySelectorAll<HTMLTextAreaElement>(
    ".textWidgetAnnotation textarea",
  )) {
    const lines = Number(RULED.exec(area.name)?.[1] ?? 0);
    const size = parseFloat(getComputedStyle(area).fontSize);
    if (!lines || !size || !area.clientHeight) continue;
    const { over, line } = lineSpacing(area.clientHeight / size, lines);
    area.style.paddingTop = `${over.toFixed(3)}em`;
    area.style.lineHeight = line.toFixed(3);
  }
}
