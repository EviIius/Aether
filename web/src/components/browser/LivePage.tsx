import { useEffect, useRef, useState } from "react";
import { CornerDownLeft, Delete, Keyboard, Lock } from "lucide-react";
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
import type { BrowserFocus } from "@/lib/api";

/** A picture of the page, sized for this box. */
export type Frame = { src: string; width: number; height: number };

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
 * (or the wheel) scrolls. Pictures stay in memory; nothing here reaches a model. */
export function LivePage({
  title,
  fallback,
  preview,
  onTap,
  onScroll,
}: {
  title: string;
  /** A still picture while the live one isn't coming. */
  fallback: string;
  /** Only for /design: a picture instead of the live stream. */
  preview?: Frame;
  onTap: (x: number, y: number) => void;
  onScroll: (x: number, y: number, dy: number) => Promise<unknown>;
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
    moved: boolean;
    id: number;
  } | null>(null);
  const pending = useRef({ dy: 0, x: 0, y: 0, timer: 0, busy: false });
  useEffect(() => {
    if (!ring) return;
    const timer = window.setTimeout(() => setRing(null), 400);
    return () => window.clearTimeout(timer);
  }, [ring]);

  useEffect(() => {
    if (preview) return;
    const element = holder.current;
    if (!element) return;
    let timer = 0;
    const measure = () => {
      const width = Math.round(element.clientWidth);
      if (width < 50) return;
      const height = Math.round(
        Math.min(window.innerHeight * (width < 600 ? 0.58 : 0.66), 1400),
      );
      setBox((old) =>
        old &&
        Math.abs(old.width - width) < 8 &&
        Math.abs(old.height - height) < 40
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
  }, [preview]);

  useEffect(() => {
    if (preview || !box) return;
    let got = false;
    const source = new EventSource(
      `/api/browser/live?width=${box.width}&height=${box.height}`,
    );
    source.addEventListener("browser.frame", (event) => {
      const data = JSON.parse((event as MessageEvent).data) as {
        data: string;
        width: number;
        height: number;
      };
      got = true;
      setStill(false);
      setFrame({
        src: "data:image/jpeg;base64," + data.data,
        width: data.width || box.width,
        height: data.height || box.height,
      });
    });
    source.onerror = () => {
      if (!got) setStill(true);
    };
    return () => source.close();
  }, [box, preview]);

  useEffect(() => {
    // The wheel scrolls the page, not the sheet: a native listener can stop the sheet.
    const element = holder.current;
    if (!element) return;
    const wheel = (event: WheelEvent) => {
      event.preventDefault();
      scrollBy(event.clientX, event.clientY, event.deltaY);
    };
    element.addEventListener("wheel", wheel, { passive: false });
    return () => element.removeEventListener("wheel", wheel);
  });

  const shown = still || !frame ? null : frame;
  const toPage = (clientX: number, clientY: number) => {
    const image = picture.current;
    const size = shown ?? { width: 1280, height: 900 };
    if (!image) return { x: 0, y: 0, scale: 1, left: 0, top: 0 };
    const rect = image.getBoundingClientRect();
    const scale = size.width / Math.max(rect.width, 1);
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
    }, 120);
  };
  const scrollBy = (clientX: number, clientY: number, dy: number) => {
    const at = toPage(clientX, clientY);
    const wait = pending.current;
    wait.x = at.x;
    wait.y = at.y;
    wait.dy += dy * at.scale;
    schedule();
  };

  return (
    <div
      ref={holder}
      className="browser-live"
      data-slot="browser-live"
      data-live={shown ? "yes" : "no"}
      data-width={shown?.width}
      data-height={shown?.height}
      data-vaul-no-drag
      onPointerDown={(event) => {
        if (event.button !== 0) return;
        event.currentTarget.setPointerCapture?.(event.pointerId);
        press.current = {
          x: event.clientX,
          y: event.clientY,
          lastY: event.clientY,
          moved: false,
          id: event.pointerId,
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
          scrollBy(event.clientX, event.clientY, down.lastY - event.clientY);
          down.lastY = event.clientY;
        }
      }}
      onPointerUp={(event) => {
        const down = press.current;
        press.current = null;
        if (!down || down.moved || down.id !== event.pointerId) return;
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
