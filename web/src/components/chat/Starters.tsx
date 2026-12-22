import type { ComponentType } from "react";
import {
  AudioLines,
  BookOpen,
  ListChecks,
  Newspaper,
  NotebookText,
  ScrollText,
  Stamp,
} from "lucide-react";

export type Starter = {
  label: string;
  icon: ComponentType<{ "aria-hidden"?: boolean }>;
  onPick: () => void;
};
export const STARTER_ICONS = {
  news: Newspaper,
  notes: NotebookText,
  audio: AudioLines,
  files: BookOpen,
  summary: ScrollText,
  actions: ListChecks,
  decisions: Stamp,
};

/** A few ways to begin, in one quiet row: it scrolls sideways on a phone. */
export function Starters({ items }: { items: Starter[] }) {
  if (!items.length) return null;
  return (
    <div
      data-slot="suggestion-chips"
      role="group"
      aria-label="Ways to start"
      className="starters"
    >
      {items.map(({ label, icon: Icon, onPick }) => (
        <button key={label} type="button" onClick={onPick}>
          <Icon aria-hidden />
          {label}
        </button>
      ))}
    </div>
  );
}
