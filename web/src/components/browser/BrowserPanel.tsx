import { useEffect, useRef, useState } from "react";
import { X } from "lucide-react";
import { IconButton } from "@/components/app/IconButton";
import { useUI } from "@/stores/ui";
import { BrowserBody } from "./BrowserSheet";

const KEY = "aether-browser-panel-w";
const MIN = 360;

function widest() {
  return Math.max(MIN, Math.round(window.innerWidth * 0.72));
}

function remembered() {
  try {
    const saved = Number(localStorage.getItem(KEY));
    if (saved >= MIN) return Math.min(saved, widest());
  } catch {
    /* The default width works without browser storage. */
  }
  return Math.min(
    widest(),
    Math.max(MIN, Math.round(window.innerWidth * 0.42)),
  );
}

/** Aether's browser beside the chat on a computer, as Claude shows a file or a page: the
 * chat stays on the left, the page lives on the right. Drag the edge (or use the arrow
 * keys on it) to make it wider or narrower; the width is remembered. On a phone or a
 * narrow window the browser opens as a sheet instead (BrowserSheet). */
export default function BrowserPanel({
  closing = false,
}: {
  /** Playing its way out: the app unmounts it when the animation ends. */
  closing?: boolean;
}) {
  const set = useUI((ui) => ui.set);
  const [width, setWidth] = useState(remembered);
  const drag = useRef<{ id: number } | null>(null);

  const keep = (value: number) => {
    const next = Math.round(Math.min(widest(), Math.max(MIN, value)));
    setWidth(next);
    return next;
  };
  const save = (value: number) => {
    try {
      localStorage.setItem(KEY, String(value));
    } catch {
      /* The width still changes for this visit. */
    }
  };
  useEffect(() => {
    const fit = () => setWidth((value) => Math.min(value, widest()));
    window.addEventListener("resize", fit);
    return () => window.removeEventListener("resize", fit);
  }, []);

  return (
    <aside
      className="browser-panel"
      data-slot="browser-panel"
      data-state={closing ? "closed" : "open"}
      aria-label="Aether's browser"
      aria-hidden={closing || undefined}
      inert={closing || undefined}
      style={{ width, ["--browser-panel-w" as string]: `${width}px` }}
    >
      <div
        role="separator"
        aria-orientation="vertical"
        aria-label="Resize the browser panel"
        aria-valuenow={width}
        aria-valuemin={MIN}
        aria-valuemax={widest()}
        tabIndex={0}
        className="browser-panel-edge"
        onPointerDown={(event) => {
          if (event.button !== 0) return;
          event.preventDefault();
          event.currentTarget.setPointerCapture?.(event.pointerId);
          drag.current = { id: event.pointerId };
        }}
        onPointerMove={(event) => {
          if (drag.current?.id !== event.pointerId) return;
          keep(window.innerWidth - event.clientX);
        }}
        onPointerUp={(event) => {
          if (drag.current?.id !== event.pointerId) return;
          drag.current = null;
          save(keep(window.innerWidth - event.clientX));
        }}
        onPointerCancel={() => {
          drag.current = null;
        }}
        onKeyDown={(event) => {
          const step = event.shiftKey ? 96 : 24;
          if (event.key === "ArrowLeft") save(keep(width + step));
          else if (event.key === "ArrowRight") save(keep(width - step));
          else return;
          event.preventDefault();
        }}
      />
      <div className="browser-panel-inner">
        <header className="browser-panel-head">
          <h2 className="text-sm font-medium">Aether's browser</h2>
          <IconButton
            label="Close the browser panel"
            onClick={() => set({ browser: false })}
          >
            <X />
          </IconButton>
        </header>
        <div className="min-h-0 flex-1">
          <BrowserBody layout="panel" closing={closing} />
        </div>
      </div>
    </aside>
  );
}
