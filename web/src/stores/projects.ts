import { create } from "zustand";
import type { Chat } from "@/lib/api";
import type { Folder } from "@/lib/projects";
import { markUnfinished } from "@/lib/pwa";

/** What the project sheet is open on. It's drawn once, by the app shell, so the side menu, a
 * chat's menu and the project's own page all open the same one. */
export type ProjectOpening =
  /** A new project; with a chat, that chat moves into it. */
  | { kind: "new"; chat?: Chat }
  /** Its name, icon and colour. */
  | { kind: "look"; project: Folder }
  | { kind: "instructions"; id: string }
  | { kind: "files"; id: string; view?: FilesView };
export type FilesView = "list" | "text" | "library";

export const useProjectSheet = create<{
  opening: ProjectOpening | null;
  /** Changes with every opening, so the sheet starts fresh. */
  key: number;
  /** What had the focus, to give it back. */
  from: HTMLElement | null;
}>(() => ({ opening: null, key: 0, from: null }));

export const openProject = (opening: ProjectOpening) =>
  useProjectSheet.setState((state) => ({
    opening,
    key: state.key + 1,
    from:
      document.activeElement instanceof HTMLElement
        ? document.activeElement
        : null,
  }));
export const closeProject = () => useProjectSheet.setState({ opening: null });

const unsaved = new Map<string, string>();
/** Words that were typed into a sheet which closed before they were saved. They're there again
 * when it's opened the next time. */
export const unsavedWords = (key: string) => unsaved.get(key);
export function keepWords(key: string, text?: string) {
  if (text === undefined) unsaved.delete(key);
  else unsaved.set(key, text);
  markUnfinished("project", unsaved.size > 0);
}

/** A file on its way into a project: kept here, so it goes on while you look elsewhere. */
export type ProjectUpload = {
  key: string;
  project: string;
  name: string;
  percent: number;
  /** Why it didn't get there. */
  problem?: string;
};
export const useProjectUploads = create<{ uploads: ProjectUpload[] }>(() => ({
  uploads: [],
}));
