import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { CornerDownLeft, Delete, Keyboard, Lock, Sparkles } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogTitle,
} from "@/components/ui/alert-dialog";
import type { BrowserFocus, BrowserInput } from "@/lib/api";

/** A picture of the page, sized for this box, and where the page was scrolled in it. */
export type Frame = {
  src: string;
  width: number;
  height: number;
  scroll?: number;
};

/** A button that finishes something, waiting for Jake's yes. */
export type Ask = {
  name: string;
  how: "tap" | "key" | "button";
  press: () => Promise<unknown>;
};

function clip(text: string, size = 60) {
  return text.length > size ? text.slice(0, size - 1) + "…" : text;
}

/** The page in Aether's browser, live: the server lays it out for this box and streams a
 * picture whenever it changes. A tap presses or focuses what's under the finger; a swipe
 * (or the wheel) scrolls. Scrolling moves the picture at once and lines it up with the
 * page when the next picture arrives, so it feels local. Pictures stay in memory; nothing
 * here reaches a model. */
export function LivePage({
  title,
  fallback,
  preview,
  fill = false,
  working = "",
  onTap,
  onScroll,
}: {
  title: string;
  /** Fill the space it's given (beside the chat) instead of a height of its own. */
  fill?: boolean;
  /** What Aether is doing with the page now ("Looking at the page"), shown over it. */
  working?: string;
  /** A still picture while the live one isn't coming. */
  fallback: string;
  /** Only for /design: a picture instead of the live stream. */
  preview?: Frame;
  onTap: (x: number, y: number) => void;
  onScroll: (x: number, y: number, dy: number) => Promise<BrowserInput>;
}) {
  const holder = useRef<HTMLDivElement>(null);
  const picture = useRef<HTMLImageElement>(null);
  const [box, setBox] = useState<{ width: number; height: number } | null>(
    null,
  );
  const [frame, setFrame] = useState<Frame | null>(preview ?? null);
  const [still, setStill] = useState(false);
  const [ring, setRing] = useState<{ x: number; y: number; n: number } | null>(
    null,
  );
  const press = useRef<{
    x: number;
    y: number;
    lastY: number;
    lastT: number;
    speed: number;
    moved: boolean;
    id: number;
    touch: boolean;
  } | null>(null);
  const pending = useRef({ dy: 0, x: 0, y: 0, timer: 0, busy: false });
  // Where the page is in the picture shown, where it's heading, and when Jake last
  // scrolled. `inner`: the page scrolls a box of its own, so the picture can't move ahead.
  const view = useRef({ shown: 0, want: 0, active: 0, inner: false });
  const fling = useRef(0);
  const shown = still || !frame ? null : frame;

  useEffect(() => {
    if (!ring) return;
    const timer = window.setTimeout(() => setRing(null), 400);
    return () => window.clearTimeout(timer);
  }, [ring]);

  useEffect(() => {
    view.current.inner = false; // A new page: try moving ahead again.
  }, [title]);

  useEffect(() => {
    if (preview) return;
    const element = holder.current;
    if (!element) return;
    let timer = 0;
    const measure = () => {
      const width = Math.round(element.clientWidth);
      if (width < 50) return;
      const height = fill
        ? Math.round(element.clientHeight)
        : Math.round(
            Math.min(window.innerHeight * (width < 600 ? 0.58 : 0.66), 1400),
          );
      if (height < 50) return;
      setBox((old) =>
        old &&
        Math.abs(old.width - width) < 8 &&
        Math.abs(old.height - height) < (fill ? 8 : 40)
          ? old
          : { width, height },
      );
    };
    measure();
    const observer = new ResizeObserver(() => {
      window.clearTimeout(timer);
      timer = window.setTimeout(measure, 250);
    });
    observer.observe(element);
    return () => {
      observer.disconnect();
      window.clearTimeout(timer);
    };
  }, [preview, fill]);

  useEffect(() => {
    if (preview || !box) return;
    let got = false;
    const scale =
      Math.round(Math.min(2, Math.max(1, window.devicePixelRatio || 1)) * 4) /
      4;
    const source = new EventSource(
      `/api/browser/live?width=${box.width}&height=${box.height}&scale=${scale}`,
    );
    source.addEventListener("browser.frame", (event) => {
      const data = JSON.parse((event as MessageEvent).data) as {
        data: string;
        width: number;
        height: number;
        scroll?: number;
      };
      got = true;
      setStill(false);
      setFrame({
        src: "data:image/jpeg;base64," + data.data,
        width: data.width || box.width,
        height: data.height || box.height,
        scroll: data.scroll ?? 0,
      });
    });
    source.onerror = () => {
      if (!got) setStill(true);
    };
    return () => source.close();
  }, [box, preview]);

  /** Move the picture by how far the page is heading beyond where the picture shows it. */
  const place = () => {
    const image = picture.current;
    if (!image) return;
    const state = view.current;
    if (!shown || state.inner) {
      image.style.transform = "";
      return;
    }
    const shift = (state.shown - state.want) * fit(shown).k;
    image.style.transform =
      Math.abs(shift) < 0.5 ? "" : `translateY(${shift.toFixed(1)}px)`;
  };

  useLayoutEffect(() => {
    // A new picture: it shows the page where it now is. Once Jake stops scrolling, trust it.
    const state = view.current;
    state.shown = shown?.scroll ?? 0;
    const wait = pending.current;
    if (Date.now() - state.active > 700 && !wait.busy && !wait.dy)
      state.want = state.shown;
    place();
  });

  /** How the picture sits in the box: shown whole, from the top left, `k` screen pixels
   * to a page pixel. */
  const fit = (size: { width: number; height: number }) => {
    const rect = holder.current?.getBoundingClientRect();
    if (!rect) return { rect: null, k: 1 };
    const k = fill
      ? Math.min(
          rect.width / Math.max(size.width, 1),
          rect.height / Math.max(size.height, 1),
        )
      : rect.width / Math.max(size.width, 1);
    return { rect, k: k || 1 };
  };
  const toPage = (clientX: number, clientY: number) => {
    const size = shown ?? { width: 1280, height: 900 };
    const { rect, k } = fit(size);
    if (!rect) return { x: 0, y: 0, scale: 1, left: 0, top: 0 };
    const scale = 1 / k;
    return {
      x: Math.max(0, Math.min(size.width, (clientX - rect.left) * scale)),
      y: Math.max(0, Math.min(size.height, (clientY - rect.top) * scale)),
      scale,
      left: clientX - rect.left,
      top: clientY - rect.top,
    };
  };
  const flush = () => {
    const wait = pending.current;
    if (wait.busy || !wait.dy) return;
    const dy = Math.round(wait.dy);
    wait.dy = 0;
    wait.busy = true;
    void onScroll(Math.round(wait.x), Math.round(wait.y), dy)
      .then((result) => {
        const state = view.current;
        if (result.inner) {
          state.inner = true;
          state.want = state.shown;
        } else if (typeof result.scroll === "number")
          state.want = Math.max(0, result.scroll + wait.dy);
        place();
      })
      .catch(() => undefined)
      .finally(() => {
        wait.busy = false;
        if (wait.dy) schedule();
      });
  };
  const schedule = () => {
    const wait = pending.current;
    if (wait.timer) return;
    wait.timer = window.setTimeout(() => {
      wait.timer = 0;
      flush();
    }, 60);
  };
  const scrollBy = (clientX: number, clientY: number, dy: number) => {
    if (!dy) return;
    const at = toPage(clientX, clientY);
    const wait = pending.current;
    const state = view.current;
    wait.x = at.x;
    wait.y = at.y;
    wait.dy += dy * at.scale;
    state.active = Date.now();
    if (!state.inner) state.want = Math.max(0, state.want + dy * at.scale);
    place();
    schedule();
  };
  const scroller = useRef(scrollBy);
  scroller.current = scrollBy;

  useEffect(() => {
    // The wheel scrolls the page, not the sheet: a native listener can stop the sheet.
    const element = holder.current;
    if (!element) return;
    const wheel = (event: WheelEvent) => {
      event.preventDefault();
      const lines =
        event.deltaMode === 1 ? 40 : event.deltaMode === 2 ? 800 : 1;
      scroller.current(event.clientX, event.clientY, event.deltaY * lines);
    };
    element.addEventListener("wheel", wheel, { passive: false });
    return () => element.removeEventListener("wheel", wheel);
  }, []);

  useEffect(() => () => cancelAnimationFrame(fling.current), []);

  /** A flick keeps the page moving for a moment, slowing down, as a phone's own does. */
  const coast = (clientX: number, clientY: number, speed: number) => {
    cancelAnimationFrame(fling.current);
    if (window.matchMedia?.("(prefers-reduced-motion: reduce)").matches) return;
    let last = performance.now();
    let velocity = speed;
    const step = (now: number) => {
      const dt = Math.min(48, now - last);
      last = now;
      scroller.current(clientX, clientY, velocity * dt);
      velocity *= Math.pow(0.95, dt / 16);
      if (Math.abs(velocity) > 0.03)
        fling.current = requestAnimationFrame(step);
    };
    fling.current = requestAnimationFrame(step);
  };

  return (
    <div
      ref={holder}
      className="browser-live"
      data-slot="browser-live"
      data-live={shown ? "yes" : "no"}
      data-fill={fill ? "yes" : undefined}
      data-working={working ? "yes" : undefined}
      data-width={shown?.width}
      data-height={shown?.height}
      data-vaul-no-drag
      onPointerDown={(event) => {
        if (event.button !== 0) return;
        cancelAnimationFrame(fling.current);
        event.currentTarget.setPointerCapture?.(event.pointerId);
        press.current = {
          x: event.clientX,
          y: event.clientY,
          lastY: event.clientY,
          lastT: performance.now(),
          speed: 0,
          moved: false,
          id: event.pointerId,
          touch: event.pointerType === "touch",
        };
      }}
      onPointerMove={(event) => {
        const down = press.current;
        if (!down || down.id !== event.pointerId) return;
        if (
          !down.moved &&
          Math.hypot(event.clientX - down.x, event.clientY - down.y) > 10
        )
          down.moved = true;
        if (down.moved) {
          const now = performance.now();
          const dy = down.lastY - event.clientY;
          down.speed =
            0.7 * (dy / Math.max(now - down.lastT, 1)) + 0.3 * down.speed;
          down.lastT = now;
          scrollBy(event.clientX, event.clientY, dy);
          down.lastY = event.clientY;
        }
      }}
      onPointerUp={(event) => {
        const down = press.current;
        press.current = null;
        if (!down || down.id !== event.pointerId) return;
        if (down.moved) {
          if (down.touch && Math.abs(down.speed) > 0.3)
            coast(event.clientX, event.clientY, down.speed);
          return;
        }
        const at = toPage(event.clientX, event.clientY);
        setRing({ x: at.left, y: at.top, n: Date.now() });
        onTap(Math.round(at.x), Math.round(at.y));
      }}
      onPointerCancel={() => {
        press.current = null;
      }}
    >
      <img
        ref={picture}
        src={shown?.src ?? fallback}
        alt={`The page, live: ${title}. Tap to press a button or choose a field; swipe to scroll.`}
        draggable={false}
      />
      {ring && (
        <span
          key={ring.n}
          className="browser-tap"
          data-slot="browser-tap"
          style={{ left: ring.x, top: ring.y }}
          aria-hidden
        />
      )}
      {!shown && !preview && (
        <span className="browser-live-badge">Still picture</span>
      )}
      {working && (
        <span
          className="browser-agent"
          data-slot="browser-agent"
          role="status"
          key={working}
        >
          <Sparkles aria-hidden />
          <span className="truncate">Aether · {working}</span>
        </span>
      )}
    </div>
  );
}

/** Where Jake's typing goes: the field that has the keyboard on the page. The text goes
 * to the page and is forgotten; a password field hides it here too. */
export function TypeBar({
  focus,
  busy,
  onType,
  onKey,
}: {
  focus: BrowserFocus | null;
  busy: boolean;
  onType: (text: string) => void;
  onKey: (key: string) => void;
}) {
  const input = useRef<HTMLInputElement>(null);
  const secret = !!focus?.secret;
  useEffect(() => {
    // On a computer, typing can start at once; on a phone the keyboard waits for a tap.
    if (focus && window.matchMedia?.("(pointer: fine)").matches)
      input.current?.focus({ preventScroll: true });
  }, [focus]);
  return (
    <form
      className="browser-type bg-background"
      data-slot="browser-type"
      onSubmit={(event) => {
        event.preventDefault();
        const element = input.current;
        if (!element) return;
        const text = element.value;
        element.value = "";
        if (text) onType(text);
        else onKey("Enter");
      }}
    >
      <label htmlFor="browser-type" className="browser-type-label">
        {secret ? <Lock aria-hidden /> : <Keyboard aria-hidden />}
        <span className="min-w-0">
          {focus
            ? `Typing into ${clip(focus.label)}`
            : "Tap a field on the page, then type here"}
          {secret && (
            <span className="text-fg-3">
              {" "}
              · hidden, never saved or shown to a model
            </span>
          )}
        </span>
      </label>
      <div className="flex gap-2">
        <Input
          id="browser-type"
          ref={input}
          type={secret ? "password" : "text"}
          autoComplete="off"
          autoCorrect="off"
          autoCapitalize="off"
          spellCheck={false}
          enterKeyHint="send"
          className="min-h-11"
        />
        <Button type="submit" className="min-h-11" disabled={busy}>
          Type
        </Button>
      </div>
      <div className="flex flex-wrap gap-1" role="group" aria-label="Keys">
        <Button
          type="button"
          variant="outline"
          size="sm"
          disabled={busy}
          onClick={() => onKey("Tab")}
        >
          Next field
        </Button>
        <Button
          type="button"
          variant="outline"
          size="sm"
          disabled={busy}
          aria-label="Backspace"
          onClick={() => onKey("Backspace")}
        >
          <Delete aria-hidden />
        </Button>
        <Button
          type="button"
          variant="outline"
          size="sm"
          disabled={busy}
          onClick={() => onKey("Enter")}
        >
          <CornerDownLeft aria-hidden />
          Enter
        </Button>
      </div>
    </form>
  );
}

/** Jake's yes before a button that finishes something: submit, send, pay, sign… */
export function ConfirmPress({
  ask,
  onClose,
}: {
  ask: Ask | null;
  onClose: () => void;
}) {
  const form = ask?.name === "the form";
  const name = clip(ask?.name ?? "");
  return (
    <AlertDialog open={!!ask} onOpenChange={(open) => !open && onClose()}>
      <AlertDialogContent>
        <AlertDialogTitle>
          {form ? "Send this form?" : `Press “${name}”?`}
        </AlertDialogTitle>
        <AlertDialogDescription>
          {ask?.how === "key"
            ? form
              ? "Enter sends the form on this page. "
              : `Enter presses “${name}” on this page. `
            : ""}
          It finishes something, like sending, signing or paying, and the site
          may not let you take it back.
        </AlertDialogDescription>
        <AlertDialogFooter>
          <AlertDialogCancel>Don't press</AlertDialogCancel>
          <AlertDialogAction
            onClick={() => {
              const waiting = ask;
              onClose();
              void waiting?.press();
            }}
          >
            {form ? "Send it" : `Press ${name}`}
          </AlertDialogAction>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  );
}
