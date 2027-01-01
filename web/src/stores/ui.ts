import { create } from "zustand";
import { readTheme, type ThemePreference } from "@/lib/theme";
import { readPalette, type PaletteId } from "@/lib/palettes";
import type { GreetingMode } from "@/lib/greetings";
import type { ReaderDraft } from "@/lib/files";
import type { Moment } from "@/lib/meetings";
import type { Editing } from "@/lib/craft";
function readGreeting(): GreetingMode {
  try {
    const value = localStorage.getItem("workbench-greeting");
    return value === "surprise" || value === "english" ? value : "languages";
  } catch {
    return "languages";
  }
}
function readStatusWords(): "playful" | "plain" {
  try {
    return localStorage.getItem("workbench-status-words") === "plain"
      ? "plain"
      : "playful";
  } catch {
    return "playful";
  }
}
type UI = {
  theme: ThemePreference;
  palette: PaletteId;
  greeting: GreetingMode;
  sidebar: boolean;
  collapsed: boolean;
  collapsedBeforeStudio?: boolean;
  panel: boolean;
  settings: boolean;
  settingsPane: string;
  /** On a phone, Settings opens on its list of sections; a section opens on top of it. */
  settingsHome: boolean;
  /** Aether's own browser (P4.1): beside the chat on a computer, a sheet on a phone. */
  browser: boolean;
  /** A file open in the reader: beside the chat on a computer, full screen on a phone. */
  reader: {
    ref: string;
    name: string;
    draft?: ReaderDraft;
    /** Of a recording: where it opens. A new `key` goes there again. */
    moment?: Moment & { key: number };
    /** Of a presentation: the slide it opens at, from 0, likewise. */
    slide?: { at: number; key: number };
  } | null;
  /** A file in its full editor, over everything else. */
  craft: Editing | null;
  /** A meeting is to be recorded: the message box that comes up next starts it. */
  record: boolean;
  command: boolean;
  choosePreset: boolean;
  answerFont: "serif" | "sans";
  textSize: "S" | "M" | "L";
  reduceMotion: "system" | "always";
  statusWords: "playful" | "plain";
  name: string;
  set: (patch: Partial<Omit<UI, "set">>) => void;
};
export const useUI = create<UI>((set) => ({
  theme: readTheme(),
  palette: readPalette(),
  greeting: readGreeting(),
  sidebar: false,
  collapsed: false,
  panel: false,
  settings: false,
  settingsPane: "Appearance",
  settingsHome: true,
  browser: false,
  reader: null,
  craft: null,
  record: false,
  command: false,
  choosePreset: false,
  answerFont: "serif",
  textSize: "M",
  reduceMotion: "system",
  statusWords: readStatusWords(),
  name: "",
  set: (patch) => {
    if (patch.greeting) {
      try {
        localStorage.setItem("workbench-greeting", patch.greeting);
      } catch {
        /* The control still works when browser storage is unavailable. */
      }
    }
    if (patch.statusWords) {
      try {
        localStorage.setItem("workbench-status-words", patch.statusWords);
      } catch {
        /* The control still works when browser storage is unavailable. */
      }
    }
    set({
      ...(patch.sidebar ? { panel: false } : {}),
      // One thing on the right at a time: chat controls, Aether's browser or a file.
      ...(patch.panel ? { sidebar: false, browser: false, reader: null } : {}),
      ...(patch.browser ? { panel: false, reader: null } : {}),
      ...(patch.reader ? { panel: false, browser: false } : {}),
      ...(patch.settings || patch.command
        ? { sidebar: false, panel: false }
        : {}),
      // Opening Settings at a named section goes straight there; opening it plainly
      // shows the list (phones only draw the list).
      ...(patch.settings ? { settingsHome: !patch.settingsPane } : {}),
      ...(patch.settingsPane && patch.settings === undefined
        ? { settingsHome: false }
        : {}),
      ...patch,
    });
  },
}));
