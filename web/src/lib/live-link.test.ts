import { afterEach, expect, it, vi } from "vitest";
import { LiveError, LiveLink, type LiveMeta } from "./live-link";

afterEach(() => {
  vi.unstubAllGlobals();
});

class FakeSocket {
  static OPEN = 1;
  static last: FakeSocket | null = null;
  readyState = 0;
  binaryType = "";
  sent: string[] = [];
  onopen: (() => void) | null = null;
  onmessage: ((event: { data: unknown }) => void) | null = null;
  onclose: ((event: { code: number }) => void) | null = null;
  constructor(public url: string) {
    FakeSocket.last = this;
  }
  send(data: string) {
    this.sent.push(data);
  }
  close() {
    this.readyState = 3;
  }
  open() {
    this.readyState = 1;
    this.onopen?.();
  }
}

function picture(meta: LiveMeta, jpeg: number[]) {
  const header = new TextEncoder().encode(JSON.stringify(meta));
  const bytes = new Uint8Array(2 + header.length + jpeg.length);
  new DataView(bytes.buffer).setUint16(0, header.length);
  bytes.set(header, 2);
  bytes.set(jpeg, 2 + header.length);
  return bytes.buffer;
}

function start() {
  vi.stubGlobal("WebSocket", FakeSocket);
  // The tests run without a page: Aether's address, and timers.
  vi.stubGlobal("window", {
    location: { href: "http://localhost:3000/c/one" },
    setTimeout,
    clearTimeout,
  });
  const frames: { meta: LiveMeta; image: Blob }[] = [];
  const gone = vi.fn();
  const link = new LiveLink(
    { width: 600, height: 700, scale: 2 },
    (meta, image) => frames.push({ meta, image }),
    gone,
  );
  link.start();
  const socket = FakeSocket.last!;
  socket.open();
  return { link, socket, frames, gone };
}

it("opens one connection on this host, sized for the box", () => {
  const { socket } = start();
  expect(socket.url).toBe(
    "ws://localhost:3000/api/browser/socket?width=600&height=700&scale=2",
  );
  expect(socket.binaryType).toBe("arraybuffer");
});

it("reads a picture: its size and scroll, then the JPEG bytes", async () => {
  const { socket, frames } = start();
  socket.onmessage?.({
    data: picture({ width: 600, height: 700, scroll: 120 }, [0xff, 0xd8, 0x01]),
  });
  expect(frames).toHaveLength(1);
  expect(frames[0].meta).toEqual({ width: 600, height: 700, scroll: 120 });
  expect(frames[0].image.type).toBe("image/jpeg");
  expect([...new Uint8Array(await frames[0].image.arrayBuffer())]).toEqual([
    0xff, 0xd8, 0x01,
  ]);
});

it("matches each answer to its question, and errors to the step that failed", async () => {
  const { link, socket } = start();
  const tap = link.send("tap", { x: 10, y: 20 });
  const key = link.send("key", { key: "Nope" });
  expect(socket.sent.map((text) => JSON.parse(text))).toEqual([
    { t: "tap", id: 1, x: 10, y: 20 },
    { t: "key", id: 2, key: "Nope" },
  ]);
  socket.onmessage?.({
    data: JSON.stringify({
      t: "reply",
      id: 2,
      error: { code: "bad_key", message: "That key isn't one Aether sends." },
    }),
  });
  socket.onmessage?.({
    data: JSON.stringify({
      t: "reply",
      id: 1,
      done: true,
      confirm: "",
      focus: { label: "Email", secret: false, send: "" },
    }),
  });
  await expect(tap).resolves.toMatchObject({
    done: true,
    focus: { label: "Email" },
  });
  await expect(key).rejects.toEqual(
    new LiveError("bad_key", "That key isn't one Aether sends."),
  );
});

it("says when the browser is gone, and doesn't try again", () => {
  const { socket, gone } = start();
  socket.onclose?.({ code: 4409 });
  expect(gone).toHaveBeenCalledOnce();
});

it("moves the mouse without waiting for an answer", () => {
  const { link, socket } = start();
  link.move(5, 6);
  expect(JSON.parse(socket.sent[0])).toEqual({ t: "move", x: 5, y: 6 });
});
