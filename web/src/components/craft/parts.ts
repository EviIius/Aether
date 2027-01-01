import type { CraftApp } from "@/lib/craft";

/** A file of an editor's, as its page gets it. */
export type Part = { bytes: ArrayBuffer; packed: boolean };

const KEPT = "aether-craft";
const shelf = async () => {
  try {
    return await caches.open(KEPT);
  } catch {
    return null; // Without storage they're fetched each time.
  }
};

/** Reads an answer as it comes, saying how much there is. */
async function read(
  response: Response,
  size: number,
  more: (bytes: number) => void,
) {
  const whole = new Uint8Array(size);
  const reader = response.body!.getReader();
  let at = 0;
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    if (at + value.length > size) throw new Error("It's larger than it says.");
    whole.set(value, at);
    at += value.length;
    more(value.length);
  }
  if (at !== size) throw new Error("Not all of it came.");
  return whole.buffer;
}

/** What an editor needs to start: its program, and the fonts it's given. This browser keeps it: an
 * editor is a page without a place of its own to keep anything, and a program is up to fifty
 * megabytes. */
export async function partsOf(
  app: CraftApp,
  share: (share: number) => void = () => {},
): Promise<Record<string, Part>> {
  const kept = await shelf();
  const wanted = [...app.large, ...app.fonts];
  const total = wanted.reduce((sum, { bytes }) => sum + bytes, 0) || 1;
  let had = 0;
  const more = (bytes: number) => share((had += bytes) / total);
  const found = await Promise.all(
    wanted.map(async ({ path, address, bytes: size, packed }) => {
      const here = await kept?.match(address);
      if (here) {
        const bytes = await here.arrayBuffer();
        if (bytes.byteLength === size) {
          more(size);
          return [path, { bytes, packed }] as const;
        }
      }
      // It's kept here, not a second time with what the browser keeps of itself.
      const response = await fetch(address, kept ? { cache: "no-store" } : {});
      if (!response.ok || !response.body)
        throw new Error(`${app.name} couldn't be fetched.`);
      const bytes = await read(response, size, more);
      await kept?.put(address, new Response(bytes)).catch(() => {});
      return [path, { bytes, packed }] as const;
    }),
  );
  void tidy(kept, app);
  return Object.fromEntries(found);
}

/** What an earlier version of it needed goes. */
async function tidy(kept: Cache | null, app: CraftApp) {
  const wanted = [...app.large, ...app.fonts];
  const mine = new Set(wanted.map(({ address }) => address));
  const fonts = app.fonts[0]?.address.split("/").slice(0, 4).join("/");
  for (const { url } of (await kept?.keys()) ?? []) {
    const { pathname, search } = new URL(url);
    if (pathname.startsWith("/craft/fonts/")) {
      // Each editor has fonts of its own there, of the same version.
      if (!fonts || pathname.startsWith(fonts + "/")) continue;
    } else if (!pathname.startsWith(`/craft/${app.id}/`)) continue;
    if (!mine.has(pathname + search)) await kept?.delete(url);
  }
}
