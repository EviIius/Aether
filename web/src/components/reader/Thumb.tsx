import { useEffect, useLayoutEffect, useRef } from "react";
import { files, type SlidesModel } from "@/lib/files";

/** What of a slide is seen in small, when it changes. */
const SEEN = {
  ...{ childList: true, subtree: true, characterData: true, attributes: true },
  attributeFilter: ["style", "src", "d", "data-empty", "data-bullet"],
};
/** So long nothing changes before it's drawn anew. */
const PAUSE = 250;

/** A slide in small, drawn once it's near the view. `picture` is what it's drawn from, which may
 * take a while; `shape` is how wide it is for its height. A `live` one goes on looking as what it's
 * drawn from does; another one is drawn anew when it's `of` something else. */
export function Thumb({
  picture,
  shape,
  live = false,
  of,
  onDrawn,
}: {
  picture: () => Element | null | Promise<Element | null>;
  shape: number;
  live?: boolean;
  of?: string;
  onDrawn?: () => void;
}) {
  const box = useRef<HTMLSpanElement>(null);
  const now = useRef({ picture, onDrawn });
  useLayoutEffect(() => {
    now.current = { picture, onDrawn };
  });
  useEffect(() => {
    const element = box.current;
    if (!element) return;
    let gone = false;
    let timer = 0;
    const fit = () => {
      const own = element.firstElementChild;
      if (!(own instanceof HTMLElement) || !element.clientWidth) return;
      const share = element.clientWidth / parseFloat(own.style.width);
      own.style.transform = `scale(${share})`;
    };
    const draw = async () => {
      // If there's none, it stays empty.
      const from = await Promise.resolve(now.current.picture()).catch(
        () => null,
      );
      const own = from?.cloneNode(true);
      if (gone || !(own instanceof HTMLElement)) return;
      for (const image of own.querySelectorAll("img")) image.decoding = "sync";
      element.replaceChildren(own);
      fit();
      sized.observe(element);
      now.current.onDrawn?.();
      if (live) watch.observe(from!, SEEN);
    };
    const sized = new ResizeObserver(fit);
    const watch = new MutationObserver(() => {
      clearTimeout(timer);
      timer = window.setTimeout(() => void draw(), PAUSE);
    });
    const seen = new IntersectionObserver(
      (entries) => {
        watch.disconnect();
        clearTimeout(timer);
        if (!entries.at(-1)!.isIntersecting) return;
        if (!live) seen.disconnect();
        void draw();
      },
      { root: element.closest("[data-scrolls]"), rootMargin: "300px" },
    );
    seen.observe(element);
    return () => {
      gone = true;
      clearTimeout(timer);
      sized.disconnect();
      watch.disconnect();
      seen.disconnect();
    };
  }, [live, of]);
  return (
    <span
      ref={box}
      className="reader-thumb"
      style={{ aspectRatio: shape }}
      inert
      aria-hidden
    />
  );
}

/** A slide of a presentation that isn't open, in small. */
export function SlideThumb({
  file,
  model,
  at,
}: {
  file: string;
  model: SlidesModel;
  at: number;
}) {
  const { size, slides, version } = model;
  return (
    <Thumb
      of={version}
      shape={size.width / size.height}
      picture={async () => {
        const { drawSlide } = await import("./slide");
        const picture = (part: string) => files.picture(file, part);
        return drawSlide(slides[at]!, size, picture, false);
      }}
    />
  );
}
