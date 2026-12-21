/** A meeting recording kept in the browser while it runs (IndexedDB), piece by piece, so a
 * page that closes, crashes or is reloaded mid-meeting loses at most the last few seconds.
 * The pieces are removed once the recording is attached or discarded. */

const DB = "aether-recordings";
const VERSION = 1;

export type Unfinished = {
  id: string;
  name: string;
  type: string;
  started: number;
  updated: number;
  seconds: number;
  bytes: number;
  /** When it was handed to the upload; kept until the upload is seen to finish. */
  handed?: number;
};

let opening: Promise<IDBDatabase | null> | null = null;

function open(): Promise<IDBDatabase | null> {
  if (opening) return opening;
  opening = new Promise((resolve) => {
    try {
      if (typeof indexedDB === "undefined") return resolve(null);
      const request = indexedDB.open(DB, VERSION);
      request.onupgradeneeded = () => {
        const db = request.result;
        if (!db.objectStoreNames.contains("recordings"))
          db.createObjectStore("recordings", { keyPath: "id" });
        if (!db.objectStoreNames.contains("pieces"))
          db.createObjectStore("pieces", { keyPath: ["id", "seq"] });
      };
      request.onsuccess = () => resolve(request.result);
      request.onerror = () => resolve(null);
      request.onblocked = () => resolve(null);
    } catch {
      resolve(null);
    }
  });
  return opening;
}

function done(transaction: IDBTransaction) {
  return new Promise<void>((resolve, reject) => {
    transaction.oncomplete = () => resolve();
    transaction.onerror = () => reject(transaction.error);
    transaction.onabort = () => reject(transaction.error);
  });
}

function all<T>(request: IDBRequest<T[]>) {
  return new Promise<T[]>((resolve, reject) => {
    request.onsuccess = () => resolve(request.result);
    request.onerror = () => reject(request.error);
  });
}

/** One recording's pieces as they arrive. Storage that fails (private windows, a full
 * disk) is skipped quietly: the recording itself goes on in memory. */
export class Keeper {
  private seq = 0;
  private bytes = 0;
  private seconds = 0;
  private started = Date.now();
  private handed: number | undefined;
  private queue: Promise<void> = Promise.resolve();
  private ready: Promise<IDBDatabase | null>;
  readonly id = `${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 8)}`;

  constructor(
    private name: string,
    private type: string,
  ) {
    this.ready = open();
  }

  add(piece: Blob, seconds: number) {
    const seq = this.seq++;
    this.bytes += piece.size;
    this.seconds = seconds;
    this.queue = this.queue.then(async () => {
      const db = await this.ready;
      if (!db) return;
      try {
        // Safari keeps Blobs in IndexedDB unreliably; bytes are kept everywhere.
        const data = await piece.arrayBuffer();
        const transaction = db.transaction(
          ["recordings", "pieces"],
          "readwrite",
        );
        const now = Date.now();
        transaction.objectStore("pieces").put({ id: this.id, seq, data });
        transaction.objectStore("recordings").put(this.row(now));
        await done(transaction);
      } catch {
        // Nothing to do: storage is a safety net.
      }
    });
  }

  private row(now = Date.now()): Unfinished {
    return {
      id: this.id,
      name: this.name,
      type: this.type,
      started: this.started,
      updated: now,
      seconds: this.seconds,
      bytes: this.bytes,
      handed: this.handed,
    };
  }

  /** The recording went to the upload; keep it until the upload is seen to finish. */
  hand(name: string) {
    this.name = name;
    this.handed = Date.now();
    this.queue = this.queue.then(async () => {
      const db = await this.ready;
      if (!db || !this.bytes) return;
      try {
        const transaction = db.transaction("recordings", "readwrite");
        transaction.objectStore("recordings").put(this.row());
        await done(transaction);
      } catch {
        // A safety net only.
      }
    });
  }

  /** Wait for what's queued, then drop everything kept for this recording. */
  async forget() {
    await this.queue.catch(() => undefined);
    await forget(this.id);
  }
}

/** Recordings that were never attached or discarded (the page closed while they ran). */
export async function unfinished(): Promise<Unfinished[]> {
  const db = await open();
  if (!db) return [];
  try {
    const transaction = db.transaction("recordings", "readonly");
    const rows = await all<Unfinished>(
      transaction.objectStore("recordings").getAll(),
    );
    // A week on, a recording nobody came back for is let go.
    const old = Date.now() - 7 * 24 * 3600 * 1000;
    for (const row of rows) if (row.updated < old) void forget(row.id);
    return rows
      .filter((row) => row.bytes > 0 && row.updated >= old)
      .sort((a, b) => b.updated - a.updated);
  } catch {
    return [];
  }
}

/** The audio kept for an unfinished recording, as a file to attach. */
export async function recover(row: Unfinished): Promise<File | null> {
  const db = await open();
  if (!db) return null;
  try {
    const transaction = db.transaction("pieces", "readonly");
    const range = IDBKeyRange.bound([row.id, 0], [row.id, Infinity]);
    const pieces = await all<{ seq: number; data: ArrayBuffer }>(
      transaction.objectStore("pieces").getAll(range),
    );
    pieces.sort((a, b) => a.seq - b.seq);
    if (!pieces.length) return null;
    return new File(
      pieces.map((piece) => piece.data),
      row.name,
      { type: row.type },
    );
  } catch {
    return null;
  }
}

export async function forget(id: string) {
  const db = await open();
  if (!db) return;
  try {
    const transaction = db.transaction(["recordings", "pieces"], "readwrite");
    transaction.objectStore("recordings").delete(id);
    transaction
      .objectStore("pieces")
      .delete(IDBKeyRange.bound([id, 0], [id, Infinity]));
    await done(transaction);
  } catch {
    // Already gone.
  }
}
