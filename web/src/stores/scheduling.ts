import { create } from "zustand";
import type { Routine, When } from "@/lib/routines";
import type { Watch } from "@/lib/watches";

/** What the schedule sheet is open on. The sheet is drawn once, by the app shell, so a chat,
 * Home, the side menu and the Scheduled page all open the same one. */
export type Opening =
  | { kind: "brief" }
  | {
      kind: "watch";
      /** Change this one; without it, a new one in a chat of its own. */
      routine?: Watch;
      text?: string;
    }
  | {
      kind: "task";
      /** Change this one… */
      routine?: Routine;
      /** …or make this chat ask on a schedule; with neither, a new task gets its own chat. */
      chatId?: string;
      prompt?: string;
      when?: When;
      web?: boolean;
    };

export const useScheduling = create<{
  opening: Opening | null;
  /** Changes with every opening, so the sheet starts fresh. */
  key: number;
  /** What had the focus, to give it back. */
  from: HTMLElement | null;
}>(() => ({ opening: null, key: 0, from: null }));

export const openSchedule = (opening: Opening) =>
  useScheduling.setState((state) => ({
    opening,
    key: state.key + 1,
    from:
      document.activeElement instanceof HTMLElement
        ? document.activeElement
        : null,
  }));
export const closeSchedule = () => useScheduling.setState({ opening: null });
