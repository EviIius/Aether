import { useEffect, useRef, useState, type ReactNode } from "react";
import { X } from "lucide-react";
import { IconButton } from "@/components/app/IconButton";

const MIN = 360;
/** What's beside it is no narrower than a phone. */
const BESIDE = 340;

const menu = () => document.querySelector<HTMLElement>(".sidebar-desktop");

function widest() {
  const { innerWidth } = window;
  const room = innerWidth - (menu()?.offsetWidth ?? 0) - BESIDE;
  return Math.max(MIN, Math.min(room, Math.round(innerWidth * 0.72)));
}

function remembered(key: string, share: number) {
  try {
    const saved = Number(localStorage.getItem(key));
    if (saved >= MIN) return saved;
  } catch {
    /* The default width works without browser storage. */
  }
  return Math.max(MIN, Math.round(window.innerWidth * share));
}

/** A panel beside the chat on a computer, as Claude shows a file or a page: the chat stays
 * on the left, the panel on the right. Drag its edge (or use the arrow keys on it) to make
 * it wider or narrower; the width is remembered under `widthKey`. */
export function SidePanel({
  label,
  title,
  closeLabel,
  onClose,
  widthKey,
  share = 0.42,
  closing = false,
  actions,
  children,
  slot = "side-panel",
  head = true,
  resizeLabel = `Resize the ${label.toLowerCase()} panel`,
}: {
  label: string;
  title: ReactNode;
  closeLabel: string;
  onClose: () => void;
  widthKey: string;
  /** The window's share the panel starts at. */
  share?: number;
  /** Playing its way out: the app unmounts it when the animation ends. */
  closing?: boolean;
  /** Buttons beside the close button. */
  actions?: ReactNode;
  children: ReactNode;
  slot?: string;
  /** False when the content brings its own header (with its own close button). */
  head?: boolean;
  /** The drag edge's name for screen readers. */
  resizeLabel?: string;
}) {
  const [wanted, setWanted] = useState(() => remembered(widthKey, share));
  const [most, setMost] = useState(widest);
  const width = Math.min(wanted, most);
  const drag = useRef<{ id: number } | null>(null);

  const keep = (value: number) => {
    const next = Math.round(Math.min(widest(), Math.max(MIN, value)));
    setWanted(next);
    return next;
  };
  const save = (value: number) => {
    try {
      localStorage.setItem(widthKey, String(value));
    } catch {
      /* The width still changes for this visit. */
    }
  };
  // With a smaller window, or the side menu open, there's less room for it.
  useEffect(() => {
    const fit = () => setMost(widest());
    const watch = new ResizeObserver(fit);
    const side = menu();
    if (side) watch.observe(side);
    window.addEventListener("resize", fit);
    return () => {
      watch.disconnect();
      window.removeEventListener("resize", fit);
    };
  }, []);

  return (
    <aside
      className="browser-panel"
      data-slot={slot}
      data-state={closing ? "closed" : "open"}
      aria-label={label}
      aria-hidden={closing || undefined}
      inert={closing || undefined}
      style={{ width, ["--browser-panel-w" as string]: `${width}px` }}
    >
      <div
        role="separator"
        aria-orientation="vertical"
        aria-label={resizeLabel}
        aria-valuenow={width}
        aria-valuemin={MIN}
        aria-valuemax={most}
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
        {head && (
          <header className="browser-panel-head">
            <h2 className="min-w-0 truncate text-sm font-medium">{title}</h2>
            <span className="flex flex-none items-center gap-1">
              {actions}
              <IconButton label={closeLabel} onClick={onClose}>
                <X />
              </IconButton>
            </span>
          </header>
        )}
        <div className="min-h-0 flex-1">{children}</div>
      </div>
    </aside>
  );
}
