import { useEffect, useRef } from "react";
import { useReducedMotion } from "@/hooks/useReducedMotion";
import { RingPainter, type Colours, type Look } from "@/lib/talk/ring";

/** A colour of the palette as red, green and blue, whatever way it's written. */
function rgb(brush: CanvasRenderingContext2D, value: string) {
  brush.clearRect(0, 0, 1, 1);
  brush.fillStyle = "#888";
  brush.fillStyle = value;
  brush.fillRect(0, 0, 1, 1);
  const [r, g, b] = brush.getImageData(0, 0, 1, 1).data;
  return [r!, g!, b!] as [number, number, number];
}

function palette(element: Element): Colours {
  const style = getComputedStyle(element);
  const canvas = document.createElement("canvas");
  canvas.width = canvas.height = 1;
  const brush = canvas.getContext("2d", { willReadFrequently: true })!;
  const read = (name: string) => rgb(brush, style.getPropertyValue(name));
  return {
    line: read("--convo-line"),
    glow: read("--convo-glow"),
    quiet: read("--text-3"),
    dark: !!element.closest('[data-theme="dark"]'),
  };
}

/** The ring, at any size. `look` is asked for with every frame. */
export function Ring({ look, size }: { look: () => Look; size: number }) {
  const canvas = useRef<HTMLCanvasElement>(null);
  const still = useReducedMotion();
  const latest = useRef(look);
  latest.current = look;
  useEffect(() => {
    const element = canvas.current;
    const context = element?.getContext("2d");
    if (!element || !context) return;
    const sharp = Math.min(3, window.devicePixelRatio || 1);
    element.width = element.height = Math.round(size * sharp);
    context.scale(sharp, sharp);
    const painter = new RingPainter();
    let colours = palette(element);
    let read = 0;
    let last = 0;
    let frame = 0;
    let was = "";
    const paint = (now: number) => {
      frame = requestAnimationFrame(paint);
      // The theme may change under it.
      if (now - read > 1_000) {
        read = now;
        colours = palette(element);
        was = "";
      }
      const see = latest.current();
      if (still) {
        // Without motion it only changes with what's going on, and glows with the voice.
        const own = Math.round(see.own * 14) / 14;
        const key = `${see.mode} ${see.muted} ${own}`;
        if (key === was) return;
        was = key;
        painter.still({ ...see, own, his: 0 });
        painter.paint(context, size, { ...see, own, his: 0 }, colours, 0);
        return;
      }
      const seconds = Math.min(0.05, last ? (now - last) / 1000 : 0.016);
      last = now;
      painter.paint(context, size, see, colours, seconds);
    };
    frame = requestAnimationFrame(paint);
    return () => cancelAnimationFrame(frame);
  }, [size, still]);
  return (
    <canvas
      ref={canvas}
      className="convo-ring"
      style={{ width: size, height: size }}
      aria-hidden
    />
  );
}
