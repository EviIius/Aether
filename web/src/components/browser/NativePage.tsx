import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { aetherApp } from "@/lib/desktop";

/** Overlays that may sit where the browser is: dialogs, sheets and their backdrops, menus,
 * lists and popovers. The browser is a native view drawn above the page, so it steps
 * aside (a still picture stands in) while one of these overlaps it. */
const OVERLAYS = [
  '[role="dialog"]',
  '[role="alertdialog"]',
  '[role="menu"]',
  '[role="listbox"]',
  "[data-radix-popper-content-wrapper]",
  '[data-slot="dialog-overlay"]',
  '[data-slot="sheet-overlay"]',
  '[data-slot="drawer-overlay"]',
  '[data-slot="alert-dialog-overlay"]',
].join(",");

function overlaps(a: DOMRect, b: DOMRect) {
  return (
    a.width > 0 &&
    a.height > 0 &&
    a.left < b.right &&
    b.left < a.right &&
    a.top < b.bottom &&
    b.top < a.bottom
  );
}

/** Whether something of the app's own is open over `box`. */
function useCovered(box: React.RefObject<HTMLElement | null>) {
  const [covered, setCovered] = useState(false);
  useEffect(() => {
    let frame = 0;
    let later = 0;
    const check = () => {
      const area = box.current?.getBoundingClientRect();
      if (!area) return;
      const over = [...document.querySelectorAll(OVERLAYS)].some(
        (el) =>
          !box.current?.contains(el) &&
          overlaps(el.getBoundingClientRect(), area),
      );
      setCovered(over);
    };
    const soon = () => {
      cancelAnimationFrame(frame);
      window.clearTimeout(later);
      frame = requestAnimationFrame(check);
      later = window.setTimeout(check, 180); // Popovers place themselves a moment later.
    };
    const observer = new MutationObserver(soon);
    observer.observe(document.body, {
      childList: true,
      subtree: true,
      attributes: true,
      attributeFilter: ["data-state", "role", "style"],
    });
    check();
    return () => {
      observer.disconnect();
      cancelAnimationFrame(frame);
      window.clearTimeout(later);
    };
  }, [box]);
  return covered;
}

/** The page in Aether's browser, as the real thing: the Mac app draws its browser view
 * exactly over this box, so clicking, typing, scrolling and selecting are native. While
 * one of the app's own overlays covers it (or the panel is closing), the view steps
 * aside and a still picture of the page stands in. */
export function NativePage({
  title,
  picture,
  working = "",
  off = false,
}: {
  title: string;
  /** A still picture of the page, for while the view steps aside. */
  picture: string;
  working?: string;
  /** The panel is closing: tuck the view away at once. */
  off?: boolean;
}) {
  const box = useRef<HTMLDivElement>(null);
  const covered = useCovered(box);
  const away = off || covered;
  // A fresh still each time the view steps aside (the page may have moved on since).
  const [still, setStill] = useState(picture);

  useLayoutEffect(() => {
    const element = box.current;
    if (!element || !aetherApp) return;
    if (away) {
      aetherApp.place(null);
      setStill(
        `${picture}${picture.includes("?") ? "&" : "?"}at=${Date.now()}`,
      );
      return;
    }
    let frame = 0;
    const send = () => {
      // Inside the border: the view fills the box, the border and glow stay visible.
      const rect = element.getBoundingClientRect();
      const width = element.clientWidth;
      const height = element.clientHeight;
      const corner = parseFloat(getComputedStyle(element).borderTopLeftRadius);
      if (width < 8 || height < 8) aetherApp?.place(null);
      else
        aetherApp?.place({
          x: rect.left + element.clientLeft,
          y: rect.top + element.clientTop,
          width,
          height,
          radius: Math.max(0, (corner || 0) - element.clientLeft),
        });
    };
    // While the panel slides open the box moves: follow it for a moment, every frame.
    const until = performance.now() + 450;
    const follow = () => {
      send();
      if (performance.now() < until) frame = requestAnimationFrame(follow);
    };
    follow();
    const observer = new ResizeObserver(send);
    observer.observe(element);
    window.addEventListener("resize", send);
    return () => {
      cancelAnimationFrame(frame);
      observer.disconnect();
      window.removeEventListener("resize", send);
      aetherApp?.place(null);
    };
  }, [away, picture]);

  return (
    <div
      ref={box}
      className="browser-native"
      data-slot="browser-native"
      data-away={away ? "yes" : undefined}
      data-working={working ? "yes" : undefined}
      aria-label={`The page in Aether's browser: ${title}`}
      role="region"
    >
      {(away || !aetherApp) && (
        <img src={aetherApp ? still : picture} alt="" draggable={false} />
      )}
    </div>
  );
}
