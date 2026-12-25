import { files, type FilePicture, type ParagraphOp } from "@/lib/files";

/** Pictures that are put into a document or on a slide. One is on the page at once, by a name of its
 * own ("+1"), while the server takes it in. What's saved then names it as the server does. */

/** What can be put in: what a page shows, and what cameras make. */
const KINDS = /^image\/(png|jpeg|gif|webp|bmp|tiff|heic|heif)$/;
const ENDS = /\.(png|jpe?g|gif|webp|bmp|tiff?|heic|heif)$/i;
export const isPhoto = ({ type, name }: File) =>
  KINDS.test(type) || (!type && ENDS.test(name));

/** How large something is, in points. */
export type Size = [number, number];
type Held = {
  url: string;
  sent: Promise<FilePicture>;
  /** What the server calls it, once it says so; or why it can't take it. */
  name?: string;
  wrong?: unknown;
};

export class Photos {
  private held = new Map<string, Held>();

  /** Takes one in. Says what it's called on the page, and how large it is by itself. `lost` is told
   * if the server can't take it after all. */
  async add(file: File, lost: (name: string, error: unknown) => void) {
    const sent = files.takePicture(file);
    const own = `+${this.held.size + 1}`;
    const one: Held = { url: URL.createObjectURL(file), sent };
    this.held.set(own, one);
    let there = false;
    sent.then(
      ({ name }) => (one.name = name),
      (error) => {
        one.wrong = error;
        if (there) lost(own, error);
      },
    );
    let size: Size;
    try {
      size = await sizeOf(one.url, file);
    } catch {
      // Only the server can read it: it's shown as that has it.
      URL.revokeObjectURL(one.url);
      const { name, width, height } = await sent;
      one.url = files.taken(name);
      size = [width, height];
    }
    if (one.wrong) throw one.wrong;
    there = true;
    return { name: own, size };
  }

  /** Where the page finds one. */
  url(name: string) {
    return this.held.get(name)?.url;
  }

  /** What the server calls one, once it has it. */
  nameOf(name: string) {
    return this.held.get(name)?.name;
  }

  /** All of them have been taken in, or couldn't be. */
  async ready() {
    await Promise.allSettled([...this.held.values()].map(({ sent }) => sent));
  }

  /** What's to be saved, with the server's names for them. */
  named(ops: ParagraphOp[]): ParagraphOp[] {
    if (!this.held.size) return ops;
    return ops.map((op) => {
      if (!("runs" in op) || !op.runs?.some((run) => run.kept?.startsWith("+")))
        return op;
      const runs = op.runs.flatMap((run) => {
        if (!run.kept?.startsWith("+")) return [run];
        const { name } = this.held.get(run.kept) ?? {};
        return name ? [{ ...run, kept: `+${name}` }] : [];
      });
      return { ...op, runs };
    });
  }

  forget() {
    for (const { url } of this.held.values()) URL.revokeObjectURL(url);
    this.held.clear();
  }
}

/** How large a picture is by itself. */
async function sizeOf(url: string, file: File): Promise<Size> {
  const image = new Image();
  image.src = url;
  await image.decode();
  const { naturalWidth: wide, naturalHeight: high } = image;
  if (!wide || !high) throw new Error("nothing to see");
  const each = perInch(new DataView(await file.slice(0, 65_536).arrayBuffer()));
  return [(wide * 72) / each, (high * 72) / each];
}

/** How many pixels of a PNG are an inch: of a picture of a sharp screen it's twice as many. */
export function perInch(bytes: DataView) {
  if (bytes.byteLength < 33 || bytes.getUint32(0) !== 0x89504e47) return 96;
  for (let at = 8; at + 17 <= bytes.byteLength;) {
    const [length, kind] = [bytes.getUint32(at), bytes.getUint32(at + 4)];
    if (kind === IDAT) break;
    if (kind === PHYS && bytes.getUint8(at + 16) === 1) {
      const found = bytes.getUint32(at + 8) * 0.0254;
      return found > 96.5 && found <= 1200 ? found : 96;
    }
    at += 12 + length;
  }
  return 96;
}
const PHYS = 0x70485973;
const IDAT = 0x49444154;
