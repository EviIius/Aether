import { api, type BrowserInput } from "./api";

/** One picture's size (the page's own pixels) and where the page was scrolled in it. */
export type LiveMeta = { width: number; height: number; scroll: number };

export type LiveKind = "tap" | "scroll" | "type" | "key";

type Waiting = {
  resolve: (value: BrowserInput) => void;
  reject: (reason: Error) => void;
  timer: number;
};

/** A failed step, with the server's own words. */
export class LiveError extends Error {
  constructor(
    public code: string,
    message: string,
  ) {
    super(message);
  }
}

/** The live view's one connection to Aether's browser: pictures of the page as they change
 * (raw JPEG bytes, up to 30 a second) and the user's taps, scrolls, typing and keys the
 * other way, answered in order. If the WebSocket can't be opened at all, pictures come over
 * Server-Sent Events and input over plain requests instead, as before. */
export class LiveLink {
  private socket: WebSocket | null = null;
  private source: EventSource | null = null;
  private next = 1;
  private waiting = new Map<number, Waiting>();
  private stopped = false;
  private opened = false;
  private retry = 0;
  private timer = 0;
  private line: Promise<unknown> = Promise.resolve();

  constructor(
    private size: { width: number; height: number; scale: number },
    private onFrame: (meta: LiveMeta, image: Blob) => void,
    /** The browser closed, or Websites was turned off: no more pictures for now. */
    private onGone: () => void,
  ) {}

  start() {
    this.stopped = false;
    if (typeof WebSocket === "undefined") this.fallback();
    else this.connect();
  }

  stop() {
    this.stopped = true;
    window.clearTimeout(this.timer);
    this.socket?.close();
    this.source?.close();
    this.socket = null;
    this.source = null;
    for (const [, wait] of this.waiting) {
      window.clearTimeout(wait.timer);
      wait.reject(new LiveError("closed", "The live view closed."));
    }
    this.waiting.clear();
  }

  get live() {
    return this.socket?.readyState === WebSocket.OPEN;
  }

  /** A tap, scroll, typing or key: over the connection when it's open, else a request. */
  send(kind: LiveKind, body: Record<string, unknown>): Promise<BrowserInput> {
    const socket = this.socket;
    if (!socket || socket.readyState !== WebSocket.OPEN) {
      if (kind === "scroll") return api<BrowserInput>("/browser/scroll", body);
      // Taps, typing and keys stay in order over plain requests too.
      const result = this.line.then(() =>
        api<BrowserInput>(`/browser/${kind}`, body),
      );
      this.line = result.catch(() => undefined);
      return result;
    }
    const id = this.next++;
    return new Promise<BrowserInput>((resolve, reject) => {
      const timer = window.setTimeout(() => {
        this.waiting.delete(id);
        reject(new LiveError("browser_timeout", "The browser didn't answer."));
      }, 45_000);
      this.waiting.set(id, { resolve, reject, timer });
      socket.send(JSON.stringify({ t: kind, id, ...body }));
    });
  }

  /** The mouse moved over the page (no answer). */
  move(x: number, y: number) {
    if (this.live) this.socket?.send(JSON.stringify({ t: "move", x, y }));
  }

  private address() {
    const { width, height, scale } = this.size;
    const url = new URL(
      `/api/browser/socket?width=${width}&height=${height}&scale=${scale}`,
      window.location.href,
    );
    url.protocol = url.protocol === "https:" ? "wss:" : "ws:";
    return url.toString();
  }

  private connect() {
    let socket: WebSocket;
    try {
      socket = new WebSocket(this.address());
    } catch {
      this.fallback();
      return;
    }
    socket.binaryType = "arraybuffer";
    this.socket = socket;
    socket.onopen = () => {
      this.opened = true;
      this.retry = 0;
    };
    socket.onmessage = (event) => {
      if (typeof event.data === "string") this.text(event.data);
      else this.picture(event.data as ArrayBuffer);
    };
    socket.onclose = (event) => {
      if (this.socket !== socket) return;
      this.socket = null;
      for (const [, wait] of this.waiting) {
        window.clearTimeout(wait.timer);
        wait.reject(new LiveError("closed", "The live view reconnected."));
      }
      this.waiting.clear();
      if (this.stopped) return;
      if (event.code === 4409) {
        this.onGone();
        return;
      }
      // Never opened (a proxy without WebSockets, say): use the older way instead.
      if (!this.opened) {
        this.fallback();
        return;
      }
      this.retry += 1;
      this.timer = window.setTimeout(
        () => !this.stopped && this.connect(),
        Math.min(5000, 400 * this.retry),
      );
    };
  }

  private text(data: string) {
    let message: {
      t?: string;
      id?: number;
      error?: { code: string; message: string };
    } & Partial<BrowserInput>;
    try {
      message = JSON.parse(data);
    } catch {
      return;
    }
    if (message.t === "reply" && typeof message.id === "number") {
      const wait = this.waiting.get(message.id);
      if (!wait) return;
      this.waiting.delete(message.id);
      window.clearTimeout(wait.timer);
      if (message.error)
        wait.reject(new LiveError(message.error.code, message.error.message));
      else {
        const { t: _t, id: _id, error: _error, ...result } = message;
        wait.resolve({ done: false, ...result } as BrowserInput);
      }
    }
  }

  private picture(buffer: ArrayBuffer) {
    if (buffer.byteLength < 3) return;
    const length = new DataView(buffer).getUint16(0);
    try {
      const meta = JSON.parse(
        new TextDecoder().decode(new Uint8Array(buffer, 2, length)),
      ) as LiveMeta;
      this.onFrame(
        meta,
        new Blob([new Uint8Array(buffer, 2 + length)], { type: "image/jpeg" }),
      );
    } catch {
      // A broken picture: the next one will do.
    }
  }

  private fallback() {
    if (this.stopped || this.source) return;
    const { width, height, scale } = this.size;
    const source = new EventSource(
      `/api/browser/live?width=${width}&height=${height}&scale=${scale}`,
    );
    this.source = source;
    let got = false;
    source.addEventListener("browser.frame", (event) => {
      got = true;
      const data = JSON.parse((event as MessageEvent).data) as {
        data: string;
        width: number;
        height: number;
        scroll?: number;
      };
      const bytes = Uint8Array.from(atob(data.data), (c) => c.charCodeAt(0));
      this.onFrame(
        {
          width: data.width || width,
          height: data.height || height,
          scroll: data.scroll ?? 0,
        },
        new Blob([bytes], { type: "image/jpeg" }),
      );
    });
    source.onerror = () => {
      if (!got) this.onGone();
    };
  }
}
