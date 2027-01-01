import { queryOptions, useQuery } from "@tanstack/react-query";
import { api, ApiError, type FileInfo } from "./api";
import type { components } from "./api-types";
import { leaveReader } from "./files";
import { useMediaQuery } from "@/hooks/useMediaQuery";
import { useUI } from "@/stores/ui";

/** A full editor that's on the Mac: WordCraft, GridCraft and the others (SPEC §F28). */
export type CraftApp = components["schemas"]["CraftApp"];

export const craftApps = queryOptions({
  queryKey: ["craft"],
  queryFn: () => api<CraftApp[]>("/craft"),
  // They come and go with `make craft`.
  staleTime: 10 * 60_000,
});

/** The fonts on the Mac that Aether runs on. An editor in its sealed frame can't see them. */
export type CraftFont = components["schemas"]["CraftFont"];
export const craftFonts = queryOptions({
  queryKey: ["craft", "installed"],
  queryFn: () => api<CraftFont[]>("/craft/installed"),
  staleTime: 10 * 60_000,
});

/** Where something was on the screen: the editor opens out of it, and closes into it. */
export type Box = Pick<DOMRect, "top" | "left" | "width" | "height">;
export type Editing = {
  ref: string;
  name: string;
  app: CraftApp;
  from?: Box;
};

/** The editors need a large window and a mouse. On a phone Aether's own do better. */
export const ROOM = "(min-width: 1024px) and (any-pointer: fine)";

const ending = (name: string) =>
  name.slice(name.lastIndexOf(".")).toLowerCase();
export const editorOf = (name: string, apps: CraftApp[] = []) =>
  apps.find(({ opens }) => opens.includes(ending(name)));

/** The full editor for a file of this name, if there is one and there's room for it. */
export function useEditor(name?: string) {
  const room = useMediaQuery(ROOM);
  const { data } = useQuery({ ...craftApps, enabled: room });
  return room && name ? editorOf(name, data) : undefined;
}

const boxOf = (element?: Element | null): Box | undefined => {
  const box = element?.getBoundingClientRect();
  return box?.width ? box : undefined;
};

/** Opens a file in its full editor, out of where it's seen now. What's typed in the reader is in
 * the file by then. */
export async function openEditor(
  file: { ref: string; name: string },
  app: CraftApp,
  from?: Element | null,
) {
  if (!(await leaveReader())) return;
  useUI.getState().set({ craft: { ...file, app, from: boxOf(from) } });
}

async function send<T>(path: string, method: string, data: ArrayBuffer) {
  const response = await fetch(`/api/craft/${path}`, {
    method,
    headers: { "Content-Type": "application/octet-stream" },
    body: data,
  });
  const body = await response.json().catch(() => ({}));
  if (!response.ok)
    throw new ApiError(
      body?.error?.code ?? "save_failed",
      body?.error?.message ?? "Couldn't save the file.",
    );
  return body as T;
}
const of = (ref: string, version: string) =>
  `ref=${encodeURIComponent(ref)}&version=${encodeURIComponent(version)}`;

export const craftFiles = {
  /** The file as it is, and which version that is. */
  async read(ref: string) {
    const url = `/api/files/content?ref=${encodeURIComponent(ref)}`;
    const response = await fetch(url, { cache: "no-store" });
    if (!response.ok) throw new Error("This file couldn't be opened.");
    const version = (response.headers.get("ETag") ?? "").replace(/^W\/|"/g, "");
    return { bytes: await response.arrayBuffer(), version };
  },
  /** The fonts it's set in. */
  asked: (ref: string) =>
    api<string[]>(`/craft/asked?ref=${encodeURIComponent(ref)}`),
  async font(id: string) {
    const response = await fetch(`/api/craft/installed/${id}`);
    if (!response.ok) throw new Error("That font isn't there any more.");
    return response.arrayBuffer();
  },
  /** What the editor leaves out of it, going by the file as it saved it right after opening. */
  trial: (ref: string, version: string, data: ArrayBuffer) =>
    send<{ lost: string[] }>(`trial?${of(ref, version)}`, "POST", data),
  save: (ref: string, version: string, data: ArrayBuffer, first: boolean) =>
    send<FileInfo>(`file?${of(ref, version)}&first=${first}`, "PUT", data),
};
