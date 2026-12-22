import {
  useEffect,
  useId,
  useImperativeHandle,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
  type ComponentType,
  type KeyboardEvent,
  type Ref,
} from "react";
import { useQuery } from "@tanstack/react-query";
import {
  File as OtherFile,
  FileSpreadsheet,
  FileText,
  ImageIcon,
  Presentation,
} from "lucide-react";
import { docs, fileRef } from "@/lib/files";
import { api } from "@/lib/api";
import type { components } from "@/lib/api-types";
import { named } from "@/lib/tools";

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

const ICONS: Record<string, ComponentType> = {
  word: FileText,
  pdf: FileText,
  text: FileText,
  sheet: FileSpreadsheet,
  slides: Presentation,
  image: ImageIcon,
};
const kindOf = (name: string) =>
  /\.(xlsx|csv|tsv)$/i.test(name)
    ? "sheet"
    : /\.pptx$/i.test(name)
      ? "slides"
      : /\.(png|jpe?g|gif|webp|heic)$/i.test(name)
        ? "image"
        : "text";
/** Before a name is typed: the last few files. */
const RECENT = 4;
const MOST = 8;

/** What "@" opens over the message box: tools for this one message, then files by name.
 * The keyboard stays in the message box, which passes its keys on. */
export function ToolMenu({
  query,
  tools,
  library = false,
  onFile,
  onActive,
  open,
  ref,
  id,
}: {
  query: string;
  tools: ToolEntry[];
  /** List the Library's files too. */
  library?: boolean;
  onFile?: (ref: string, name: string) => void;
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
  const files = useMemo<ToolEntry[]>(() => {
    if (!onFile) return [];
    const all = [
      ...(own.data ?? []).map((doc) => ({
        ref: doc.ref,
        name: doc.name,
        kind: doc.kind as string,
        at: doc.updated_at,
        note: "Files",
      })),
      ...(library ? (kept.data?.documents ?? []) : []).map((doc) => ({
        ref: fileRef.library(doc.id),
        name: doc.filename,
        kind: kindOf(doc.filename),
        at: doc.updated_at,
        note: "Library",
      })),
    ].sort((a, b) => b.at.localeCompare(a.at));
    return all.map((file) => ({
      id: file.ref,
      label: file.name,
      note: file.note,
      icon: ICONS[file.kind] ?? OtherFile,
      onPick: () => onFile(file.ref, file.name),
    }));
  }, [onFile, own.data, kept.data, library]);
  const found = useMemo(() => {
    const first = named(tools, query);
    const second = named(files, query).slice(0, query.trim() ? MOST : RECENT);
    return { tools: first, files: second, all: [...first, ...second] };
  }, [tools, files, query]);
  const base = useId();
  const [active, setActive] = useState(0);
  // What's typed picks the best one again.
  useEffect(() => setActive(0), [query]);
  const at = Math.min(active, Math.max(0, found.all.length - 1));
  const option = open && found.all[at] ? `${base}-${at}` : undefined;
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
  // As high as there's room for over the message box.
  useLayoutEffect(() => {
    const el = box.current;
    const composer = el?.closest(".composer");
    if (!el || !composer) return;
    const fit = () => {
      const top = composer
        .closest(".app-main, .design-page, body")!
        .getBoundingClientRect().top;
      const room = composer.getBoundingClientRect().top - Math.max(0, top) - 64;
      el.style.setProperty("--room", `${Math.max(150, Math.round(room))}px`);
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
      if (!open || !found.all.length || event.nativeEvent.isComposing)
        return false;
      const step =
        event.key === "ArrowDown" ? 1 : event.key === "ArrowUp" ? -1 : 0;
      if (step) {
        byKey.current = true;
        setActive((at + step + found.all.length) % found.all.length);
        return true;
      }
      if (
        (event.key === "Enter" && !event.shiftKey) ||
        (event.key === "Tab" && !event.shiftKey)
      ) {
        pick(found.all[at]);
        return true;
      }
      return false;
    },
  }));
  if (!found.all.length) return null;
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
        {found.tools.length > 0 && (
          <div role="group" aria-label="Tools">
            {found.tools.map((entry, index) => row(entry, index))}
          </div>
        )}
        {found.files.length > 0 && (
          <div role="group" aria-labelledby={`${base}-files`}>
            <p id={`${base}-files`} role="presentation">
              Files
            </p>
            {found.files.map((entry, index) =>
              row(entry, found.tools.length + index),
            )}
          </div>
        )}
      </div>
    </div>
  );
}
