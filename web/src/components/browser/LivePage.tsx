import { useEffect, useRef, useState } from "react";
import {
  ChevronDown,
  ChevronUp,
  CornerDownLeft,
  Keyboard,
  Lock,
  Sparkles,
} from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogTitle,
} from "@/components/ui/alert-dialog";
import { api, type BrowserFocus, type BrowserInput } from "@/lib/api";
import {
  LiveError,
  LiveLink,
  type LiveKind,
  type LiveMeta,
} from "@/lib/live-link";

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

const SENTINEL = " ";
const KEYS: Record<string, string> = {
  Escape: "Escape",
  ArrowUp: "ArrowUp",
  ArrowDown: "ArrowDown",
  ArrowLeft: "ArrowLeft",
  ArrowRight: "ArrowRight",
  Delete: "Delete",
};

/** The page in Aether's browser, live, over one connection (`LiveLink`): the server lays
 * the page out for this box and sends a picture whenever it changes, up to 30 a second,
 * drawn here as it arrives. A tap presses or focuses what's under the finger, and then the
 * keyboard types straight into that field on the page (a hidden box here catches the keys
 * and passes each one on; a phone opens its own keyboard). A swipe or the wheel scrolls,
 * moving the picture at once and lining it up when the next one arrives. The mouse's moves
 * go along too, so menus open on hover. Pictures stay in memory and what's typed is passed
 * to the page and forgotten; nothing here reaches a model. */
export function LivePage({
  title,
  fallback,
  preview,
  previewFocus,
  fill = false,
  working = "",
  onAsk,
  onPressed,
}: {
  title: string;
  /** Fill the space it's given (beside the chat) instead of a height of its own. */
  fill?: boolean;
  /** What Aether is doing with the page now ("Looking at the page"), shown over it. */
  working?: string;
  /** A still picture while the live one isn't coming. */
  fallback: string;
  /** Only for /design: a picture instead of the live stream, and a field with the keys. */
  preview?: Frame;
  previewFocus?: BrowserFocus | null;
  /** A button that finishes something is waiting for Jake's yes. */
  onAsk: (ask: Ask) => void;
  /** A button or link was pressed: the page may have moved on. */
  onPressed: () => void;
}) {
  const holder = useRef<HTMLDivElement>(null);
  const canvas = useRef<HTMLCanvasElement>(null);
  const picture = useRef<HTMLImageElement>(null);
  const keys = useRef<HTMLInputElement>(null);
  const link = useRef<LiveLink | null>(null);
  const [box, setBox] = useState<{ width: number; height: number } | null>(
    null,
  );
  // The newest picture's size and scroll; React hears only when its size changes.
  const meta = useRef<LiveMeta | null>(
    preview
      ? {
          width: preview.width,
          height: preview.height,
          scroll: preview.scroll ?? 0,
        }
      : null,
  );
  const [live, setLive] = useState<LiveMeta | null>(meta.current);
  const [gone, setGone] = useState(false);
  const [focus, setFocus] = useState<BrowserFocus | null>(previewFocus ?? null);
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
  const hover = useRef({ frame: 0, x: 0, y: 0 });
  const decoding = useRef<{
    next: { meta: LiveMeta; image: Blob } | null;
    busy: boolean;
    count: number;
  }>({ next: null, busy: false, count: 0 });
  const composing = useRef(false);
  const tapped = useRef(false);
  const shown = preview ? live : gone ? null : live;

  useEffect(() => {
    if (!ring) return;
    const timer = window.setTimeout(() => setRing(null), 400);
    return () => window.clearTimeout(timer);
  }, [ring]);

  useEffect(() => {
    view.current.inner = false; // A new page: try moving ahead again.
  }, [title]);

  /** How the picture sits in the box: shown whole, from the top left, `k` screen pixels
   * to a page pixel. */
  const fit = (size: { width: number; height: number }) => {
    const element = holder.current;
    if (!element) return { rect: null, k: 1 };
    // Inside the border, where the picture is drawn.
    const outer = element.getBoundingClientRect();
    const rect = {
      left: outer.left + element.clientLeft,
      top: outer.top + element.clientTop,
      width: element.clientWidth,
      height: element.clientHeight,
    };
    const k = fill
      ? Math.min(
          rect.width / Math.max(size.width, 1),
          rect.height / Math.max(size.height, 1),
        )
      : rect.width / Math.max(size.width, 1);
    return { rect, k: k || 1 };
  };

  /** Move the picture by how far the page is heading beyond where the picture shows it. */
  const place = () => {
    const element = preview ? picture.current : canvas.current;
    const size = meta.current;
    if (!element) return;
    const state = view.current;
    if (!size || state.inner) {
      element.style.transform = "";
      return;
    }
    const shift = (state.shown - state.want) * fit(size).k;
    element.style.transform =
      Math.abs(shift) < 0.5 ? "" : `translateY(${shift.toFixed(1)}px)`;
  };

  /** Draw the canvas at the size the picture takes in the box. */
  const sizeCanvas = () => {
    const element = canvas.current;
    const size = meta.current;
    if (!element || !size || preview) return;
    const { k } = fit(size);
    element.style.width = `${(size.width * k).toFixed(1)}px`;
    element.style.height = `${(size.height * k).toFixed(1)}px`;
  };

  const draw = (bitmap: ImageBitmap, next: LiveMeta) => {
    const element = canvas.current;
    if (!element) return;
    if (element.width !== bitmap.width || element.height !== bitmap.height) {
      element.width = bitmap.width;
      element.height = bitmap.height;
    }
    element.getContext("2d")?.drawImage(bitmap, 0, 0);
    const old = meta.current;
    meta.current = next;
    decoding.current.count += 1;
    element.dataset.frames = String(decoding.current.count);
    if (!old || old.width !== next.width || old.height !== next.height) {
      setLive(next);
      sizeCanvas();
    }
    setGone(false);
    // A new picture shows the page where it now is. Once Jake stops scrolling, trust it.
    const state = view.current;
    state.shown = next.scroll ?? 0;
    const wait = pending.current;
    if (Date.now() - state.active > 700 && !wait.busy && !wait.dy)
      state.want = state.shown;
    place();
  };
  const drawer = useRef(draw);
  drawer.current = draw;

  useEffect(() => {
    if (preview) return;
    const element = holder.current;
    if (!element) return;
    let timer = 0;
    const measure = () => {
      sizeCanvas();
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
      sizeCanvas();
      window.clearTimeout(timer);
      timer = window.setTimeout(measure, 250);
    });
    observer.observe(element);
    return () => {
      observer.disconnect();
      window.clearTimeout(timer);
    };
    // sizeCanvas reads refs only.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [preview, fill]);

  useEffect(() => {
    if (preview || !box) return;
    const scale =
      Math.round(Math.min(2, Math.max(1, window.devicePixelRatio || 1)) * 4) /
      4;
    const decode = async () => {
      const queue = decoding.current;
      if (queue.busy) return;
      queue.busy = true;
      try {
        // Only the newest picture is drawn; any that came while decoding are skipped.
        while (queue.next) {
          const { meta: next, image } = queue.next;
          queue.next = null;
          let bitmap: ImageBitmap;
          try {
            bitmap = await createImageBitmap(image);
          } catch {
            continue;
          }
          drawer.current(bitmap, next);
          bitmap.close();
        }
      } finally {
        queue.busy = false;
      }
    };
    const connection = new LiveLink(
      { width: box.width, height: box.height, scale },
      (next, image) => {
        decoding.current.next = { meta: next, image };
        void decode();
      },
      () => setGone(true),
    );
    link.current = connection;
    connection.start();
    return () => {
      connection.stop();
      if (link.current === connection) link.current = null;
    };
  }, [box, preview]);

  const send = (
    kind: LiveKind,
    body: Record<string, unknown>,
  ): Promise<BrowserInput> => {
    const connection = link.current;
    if (connection) return connection.send(kind, body);
    return api<BrowserInput>(`/browser/${kind}`, body);
  };

  /** The keys box takes the keyboard (in the tap itself, so a phone opens its keyboard). */
  const takeKeys = (left?: number, top?: number) => {
    const element = keys.current;
    if (!element || preview) return;
    if (left !== undefined && top !== undefined) {
      element.style.left = `${Math.max(0, left)}px`;
      element.style.top = `${Math.max(0, top)}px`;
    }
    element.value = SENTINEL;
    element.focus({ preventScroll: true });
    try {
      element.setSelectionRange(1, 1);
    } catch {
      // Some input types don't take a selection.
    }
  };
  const dropKeys = () => {
    tapped.current = false;
    if (document.activeElement === keys.current) keys.current?.blur();
  };

  /** What came of a tap or key: a question first, a new field, or a note. */
  const answered = (
    result: BrowserInput,
    kind: "tap" | "key",
    body: Record<string, unknown>,
  ) => {
    if (result.confirm) {
      const name = result.confirm;
      dropKeys();
      onAsk({
        name,
        how: kind,
        press: () =>
          send(kind, { ...body, confirm: name })
            .then((again) => answered(again, kind, { ...body, confirm: name }))
            .catch(failed),
      });
      return;
    }
    if (result.note) toast(result.note, { id: "browser-note" });
    if (result.done) {
      setFocus(result.focus ?? null);
      if (!result.focus) dropKeys();
    }
    if (result.pressed) onPressed();
  };
  const failed = (problem: unknown) => {
    if (problem instanceof LiveError && problem.code === "closed") return;
    toast.error(
      problem instanceof Error && problem.message
        ? problem.message
        : "The browser couldn't do that.",
      { id: "browser-error" },
    );
  };
  const key = (name: string) => {
    void send("key", { key: name })
      .then((result) => answered(result, "key", { key: name }))
      .catch(failed);
  };
  const typed = (text: string) => {
    void send("type", { text: text.slice(0, 2000) })
      .then((result) => {
        if (result.note) toast(result.note, { id: "browser-note" });
        if (result.focus) setFocus(result.focus);
      })
      .catch(failed);
  };
  /** Whatever the keys box holds beyond its one space is typing; an empty box, Backspace. */
  const takeInput = (element: HTMLInputElement) => {
    const value = element.value;
    if (value === "") key("Backspace");
    else {
      const text = value.startsWith(SENTINEL) ? value.slice(1) : value;
      if (text) typed(text);
    }
    element.value = SENTINEL;
    try {
      element.setSelectionRange(1, 1);
    } catch {
      // As above.
    }
  };

  const toPage = (clientX: number, clientY: number) => {
    const size = meta.current ?? { width: 1280, height: 900 };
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
    void send("scroll", {
      x: Math.round(wait.x),
      y: Math.round(wait.y),
      dy,
    })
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
    // Over the live connection a scroll costs little: send them nearly as they come.
    wait.timer = window.setTimeout(
      () => {
        wait.timer = 0;
        flush();
      },
      link.current?.live ? 16 : 60,
    );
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

  useEffect(
    () => () => {
      cancelAnimationFrame(fling.current);
      cancelAnimationFrame(hover.current.frame);
    },
    [],
  );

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

  const secret = !!focus?.secret;
  const label = `The page, live: ${title}. Tap to press a button or choose a field, then type; swipe to scroll.`;
  return (
    <>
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
        // A press here never moves the focus to the sheet around it (on a phone the
        // mouse events come after the tap, and would take the keyboard away again).
        onMouseDown={(event) => event.preventDefault()}
        onClick={() => {
          // The tap again, as a click: the moment a phone surely allows its keyboard.
          if (tapped.current) takeKeys();
          tapped.current = false;
        }}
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
          if (!down) {
            // The mouse over the page: hover goes along, at most once a frame.
            if (event.pointerType !== "mouse" || preview) return;
            const at = toPage(event.clientX, event.clientY);
            hover.current.x = at.x;
            hover.current.y = at.y;
            if (!hover.current.frame)
              hover.current.frame = requestAnimationFrame(() => {
                hover.current.frame = 0;
                link.current?.move(
                  Math.round(hover.current.x),
                  Math.round(hover.current.y),
                );
              });
            return;
          }
          if (down.id !== event.pointerId) return;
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
          tapped.current = true;
          setRing({ x: at.left, y: at.top, n: Date.now() });
          // The keyboard comes now, while the tap still counts as Jake's; it goes again
          // if the tap didn't land on a field.
          takeKeys(at.left, at.top);
          const body = { x: Math.round(at.x), y: Math.round(at.y) };
          void send("tap", body)
            .then((result) => answered(result, "tap", body))
            .catch(failed);
        }}
        onPointerCancel={() => {
          press.current = null;
        }}
      >
        {preview ? (
          <img ref={picture} src={preview.src} alt={label} draggable={false} />
        ) : (
          <>
            <canvas
              ref={canvas}
              role="img"
              aria-label={label}
              aria-hidden={shown ? undefined : true}
              data-on={shown ? "yes" : "no"}
            />
            {!shown && (
              <img ref={picture} src={fallback} alt={label} draggable={false} />
            )}
          </>
        )}
        <input
          ref={keys}
          className="browser-keys"
          data-slot="browser-keys"
          type={secret ? "password" : "text"}
          aria-label={
            focus
              ? `Type into ${clip(focus.label)} on the page`
              : "Type into the page"
          }
          autoComplete="off"
          autoCorrect="off"
          autoCapitalize="off"
          spellCheck={false}
          enterKeyHint="send"
          data-1p-ignore
          data-lpignore="true"
          defaultValue={SENTINEL}
          tabIndex={-1}
          onInput={(event) => {
            if (!composing.current) takeInput(event.currentTarget);
          }}
          onCompositionStart={() => {
            composing.current = true;
          }}
          onCompositionEnd={(event) => {
            composing.current = false;
            takeInput(event.currentTarget);
          }}
          onKeyDown={(event) => {
            if (composing.current || event.nativeEvent.isComposing) return;
            const name =
              event.key === "Enter"
                ? "Enter"
                : event.key === "Tab"
                  ? event.shiftKey
                    ? "Shift+Tab"
                    : "Tab"
                  : KEYS[event.key];
            if (!name) return;
            event.preventDefault();
            event.stopPropagation();
            key(name);
          }}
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
      <div
        className="browser-focus"
        data-slot="browser-focus"
        data-secret={secret ? "yes" : undefined}
      >
        <span className="browser-focus-label" aria-live="polite">
          {secret ? <Lock aria-hidden /> : <Keyboard aria-hidden />}
          <span className="min-w-0 truncate">
            {focus ? (
              <>
                Typing into {clip(focus.label)}
                {secret && (
                  <span className="text-fg-3">
                    {" "}
                    · hidden, never saved or shown to a model
                  </span>
                )}
              </>
            ) : (
              "Tap a field on the page and type"
            )}
          </span>
        </span>
        {focus && (
          <span className="browser-focus-keys" role="group" aria-label="Keys">
            {(
              [
                [
                  "Shift+Tab",
                  "Previous field",
                  <ChevronUp key="up" aria-hidden />,
                ],
                ["Tab", "Next field", <ChevronDown key="down" aria-hidden />],
                ["Enter", "Enter", <CornerDownLeft key="enter" aria-hidden />],
              ] as const
            ).map(([name, words, icon]) => (
              <Button
                key={name}
                type="button"
                variant="ghost"
                size="sm"
                aria-label={words}
                title={words}
                // Keep the keyboard where it is: the box keeps the focus.
                onMouseDown={(event) => event.preventDefault()}
                onClick={() => {
                  key(name);
                  takeKeys();
                }}
              >
                {icon}
              </Button>
            ))}
            <Button
              type="button"
              variant="ghost"
              size="sm"
              onMouseDown={(event) => event.preventDefault()}
              onClick={() => {
                dropKeys();
                setFocus(null);
              }}
            >
              Done
            </Button>
          </span>
        )}
      </div>
    </>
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
