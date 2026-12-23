import {
  useEffect,
  useId,
  useImperativeHandle,
  useLayoutEffect,
  useRef,
  useState,
  type ComponentType,
  type KeyboardEvent,
  type Ref,
} from "react";
import { useQuery } from "@tanstack/react-query";
import { AudioLines } from "lucide-react";
import { KINDS, kindOf, type Kind } from "@/components/files/kinds";
import { docs, fileRef } from "@/lib/files";
import { api } from "@/lib/api";
import type { components } from "@/lib/api-types";
import type { Folder } from "@/lib/projects";
import { named } from "@/lib/tools";
import { useProject } from "@/hooks/useProject";
import { byDay, length, meetings } from "@/lib/meetings";
import type { AskedRecording } from "@/stores/asked";

export type ToolEntry = {
  id: string;
  label: string;
  note?: string;
  icon: ComponentType;
  words?: string;
  /** Why it can't be used here: it's listed, and says so. */
  reason?: string;
  onPick: () => void;
};
export type ToolMenuKeys = {
  /** Whether the menu took this key. */
  key: (event: KeyboardEvent) => boolean;
};

/** Before a name is typed: the last few files. */
const RECENT = 4;
const MOST = 8;

/** What "@" opens over the message box: tools for this one message, then files by name.
 * The keyboard stays in the message box, which passes its keys on. */
export function ToolMenu({
  query,
  tools,
  library = false,
  project,
  onFile,
  onRecording,
  onActive,
  open,
  ref,
  id,
}: {
  query: string;
  tools: ToolEntry[];
  /** List the Library's files too. */
  library?: boolean;
  /** List this project's files before the others. */
  project?: Pick<Folder, "id" | "name">;
  onFile?: (ref: string, name: string) => void;
  /** Ask about a recording that's written down. */
  onRecording?: (recording: AskedRecording) => void;
  /** The option the keyboard is on, for the message box's aria-activedescendant. */
  onActive: (option: string | undefined) => void;
  /** False for the moment it takes to fade away. */
  open: boolean;
  ref?: Ref<ToolMenuKeys>;
  id: string;
}) {
  const own = useQuery({
    queryKey: ["docs"],
    queryFn: docs.list,
    enabled: !!onFile,
  });
  const kept = useQuery({
    queryKey: ["library", "composer"],
    queryFn: () => api<components["schemas"]["LibraryIndex"]>("/library"),
    enabled: !!onFile && library,
  });
  const theirs = useProject(onFile && project?.id).data?.documents;
  const entry = (
    ref: string,
    name: string,
    kind: Kind,
    note?: string,
  ): ToolEntry => ({
    id: ref,
    label: name,
    note,
    icon: (KINDS[kind] ?? KINDS.other).Icon,
    onPick: () => onFile?.(ref, name),
  });
  const first = !onFile
    ? []
    : (theirs ?? []).map((doc) =>
        entry(fileRef.library(doc.id), doc.filename, kindOf(doc.filename)),
      );
  const files = !onFile
    ? []
    : [
        ...(own.data ?? []).map((doc) => ({
          at: doc.updated_at,
          entry: entry(doc.ref, doc.name, doc.kind, "Files"),
        })),
        ...(library ? (kept.data?.documents ?? []) : [])
          .filter((doc) => !theirs?.some((file) => file.id === doc.id))
          .map((doc) => ({
            at: doc.updated_at,
            entry: entry(
              fileRef.library(doc.id),
              doc.filename,
              kindOf(doc.filename),
              "Library",
            ),
          })),
      ]
        .sort((a, b) => b.at.localeCompare(a.at))
        .map((file) => file.entry);
  const spoken = useQuery({
    queryKey: ["meetings"],
    queryFn: meetings.list,
    enabled: !!onRecording,
    staleTime: 30_000,
  });
  const recordings = (onRecording ? (spoken.data ?? []) : [])
    .filter((one) => one.status === "ready")
    .map((one): ToolEntry => ({
      id: `recording:${one.id}`,
      label: one.title,
      note: [byDay([one])[0]?.day, length(one.duration_seconds)]
        .filter(Boolean)
        .join(" · "),
      icon: AudioLines,
      words: "meeting recording call",
      onPick: () =>
        onRecording?.({
          id: one.id,
          name: one.title,
          seconds: one.duration_seconds ?? undefined,
        }),
    }));
  const most = query.trim() ? MOST : RECENT;
  const groups = [
    { label: "Tools", shown: false, entries: named(tools, query) },
    {
      label: project?.name ?? "",
      shown: true,
      entries: named(first, query).slice(0, most),
    },
    {
      label: "Files",
      shown: true,
      entries: named(files, query).slice(0, most),
    },
    {
      label: "Meetings",
      shown: true,
      entries: named(recordings, query).slice(0, query.trim() ? MOST : 2),
    },
  ].filter((group) => group.entries.length);
  const all = groups.flatMap((group) => group.entries);
  const base = useId();
  const [active, setActive] = useState(0);
  // What's typed picks the best one again.
  useEffect(() => setActive(0), [query]);
  const at = Math.min(active, Math.max(0, all.length - 1));
  const option = open && all[at] ? `${base}-${at}` : undefined;
  useLayoutEffect(() => {
    onActive(option);
    return () => onActive(undefined);
  }, [option]); // eslint-disable-line react-hooks/exhaustive-deps
  const box = useRef<HTMLDivElement>(null);
  const byKey = useRef(false);
  useLayoutEffect(() => {
    if (byKey.current && option)
      document.getElementById(option)?.scrollIntoView({ block: "nearest" });
    byKey.current = false;
  }, [option]);
  // As high as there's room for: over the message box, or under one that's near the top.
  useLayoutEffect(() => {
    const el = box.current;
    const composer = el?.closest(".composer");
    if (!el || !composer) return;
    const fit = () => {
      const page = composer
        .closest(".app-main, .design-page, body")!
        .getBoundingClientRect();
      const field = composer.getBoundingClientRect();
      const over = field.top - Math.max(0, page.top) - 64;
      const under = Math.min(innerHeight, page.bottom) - field.bottom - 24;
      const below = over < 260 && under > over;
      el.dataset.side = below ? "bottom" : "top";
      el.style.setProperty(
        "--room",
        `${Math.max(150, Math.round(below ? under : over))}px`,
      );
    };
    fit();
    addEventListener("resize", fit);
    return () => removeEventListener("resize", fit);
  }, []);
  const pick = (entry: ToolEntry | undefined) => {
    if (open && entry && !entry.reason) entry.onPick();
  };
  useImperativeHandle(ref, () => ({
    key: (event) => {
      if (!open || !all.length || event.nativeEvent.isComposing) return false;
      const step =
        event.key === "ArrowDown" ? 1 : event.key === "ArrowUp" ? -1 : 0;
      if (step) {
        byKey.current = true;
        setActive((at + step + all.length) % all.length);
        return true;
      }
      if (
        (event.key === "Enter" && !event.shiftKey) ||
        (event.key === "Tab" && !event.shiftKey)
      ) {
        pick(all[at]);
        return true;
      }
      return false;
    },
  }));
  if (!all.length) return null;
  const row = (entry: ToolEntry, index: number) => {
    const Icon = entry.icon;
    return (
      <div
        key={entry.id}
        id={`${base}-${index}`}
        role="option"
        aria-selected={index === at}
        aria-disabled={!!entry.reason || undefined}
        className="tool-option"
        // The message box keeps the focus, and a phone its keyboard.
        onMouseDown={(event) => event.preventDefault()}
        onPointerMove={(event) => {
          if (event.pointerType === "mouse" && index !== at) setActive(index);
        }}
        onClick={() => pick(entry)}
      >
        <Icon />
        <span className="tool-words">
          <b>{entry.label}</b>
          {(entry.reason ?? entry.note) && (
            <small>{entry.reason ?? entry.note}</small>
          )}
        </span>
      </div>
    );
  };
  return (
    <div
      ref={box}
      id={id}
      role="listbox"
      aria-label="Tools and files"
      className="tool-menu"
      data-slot="tool-menu"
      data-state={open ? "open" : "closed"}
      aria-hidden={!open || undefined}
    >
      <div className="tool-scroll">
        {groups.map((group, index) => {
          const from = groups
            .slice(0, index)
            .reduce((count, before) => count + before.entries.length, 0);
          return (
            <div
              key={index}
              role="group"
              {...(group.shown
                ? { "aria-labelledby": `${base}-group-${index}` }
                : { "aria-label": group.label })}
            >
              {group.shown && (
                <p id={`${base}-group-${index}`} role="presentation">
                  {group.label}
                </p>
              )}
              {group.entries.map((entry, at) => row(entry, from + at))}
            </div>
          );
        })}
      </div>
    </div>
  );
}
