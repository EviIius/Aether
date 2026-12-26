import { useEffect, useRef } from "react";

/** A slide in small, drawn once it's near the view. `picture` is what it's drawn from, which may
 * take a while; `shape` is how wide it is for its height. */
export function Thumb({
  picture,
  shape,
}: {
  picture: () => Element | null | Promise<Element | null>;
  shape: number;
}) {
  const box = useRef<HTMLSpanElement>(null);
  const draw = useRef(picture);
  useEffect(() => {
    const element = box.current;
    if (!element) return;
    let gone = false;
    const observer = new IntersectionObserver(
      ([entry]) => {
        if (!entry!.isIntersecting) return;
        observer.disconnect();
        void Promise.resolve(draw.current()).then(
          (drawn) => {
            const own = drawn?.cloneNode(true);
            if (gone || !(own instanceof HTMLElement)) return;
            own.style.zoom = String(
              element.clientWidth / parseFloat(own.style.width),
            );
            element.replaceChildren(own);
          },
          () => {}, // It stays empty.
        );
      },
      { rootMargin: "300px" },
    );
    observer.observe(element);
    return () => {
      gone = true;
      observer.disconnect();
    };
  }, []);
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
