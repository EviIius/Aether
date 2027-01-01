import { useRef, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AppWindow,
  Download,
  FileSpreadsheet,
  FileText,
  MoreHorizontal,
  Palette,
  Pencil,
  Presentation,
  Search,
  Trash2,
  Upload,
} from "lucide-react";
import { toast } from "sonner";
import { Input } from "@/components/ui/input";
import { Loading } from "@/components/ui/loading";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { IconButton } from "@/components/app/IconButton";
import { SlideThumb } from "@/components/reader/Thumb";
import { Button } from "@/components/ui/button";
import { ask } from "@/lib/ask";
import { craftApps, editorOf, openEditor, ROOM } from "@/lib/craft";
import { useMediaQuery } from "@/hooks/useMediaQuery";
import { fileSize } from "@/lib/file-kinds";
import { DESIGN, docs, files, openFile, readable, type Doc } from "@/lib/files";
import { useUI } from "@/stores/ui";
import { useDesign, useSetDesign } from "./design";
import { KINDS } from "./kinds";
import { when } from "./when";

const NEW = [
  { kind: "word", label: "Blank document", Icon: FileText },
  { kind: "sheet", label: "Blank spreadsheet", Icon: FileSpreadsheet },
  { kind: "slides", label: "Blank presentation", Icon: Presentation },
] as const;

/** Files: documents, spreadsheets and presentations made or kept in Aether. Each opens in
 * the reader and saves in place, like Google Docs, Sheets and Slides. */
export function FilesPage({ fixture }: { fixture?: Doc[] }) {
  const client = useQueryClient();
  const list = useQuery({
    queryKey: ["docs"],
    queryFn: docs.list,
    enabled: !fixture,
  });
  const [filter, setFilter] = useState("");
  const [renaming, setRenaming] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [dropping, setDropping] = useState(false);
  const picker = useRef<HTMLInputElement>(null);
  const reader = useUI((ui) => ui.reader);
  const { design, model } = useDesign(!fixture);
  const setDesign = useSetDesign();
  const room = useMediaQuery(ROOM);
  const editors = useQuery({ ...craftApps, enabled: room && !fixture }).data;
  const fullOf = (name: string) => (room ? editorOf(name, editors) : undefined);
  const items = fixture ?? list.data ?? [];
  const shown = filter.trim()
    ? items.filter((item) =>
        item.name.toLowerCase().includes(filter.trim().toLowerCase()),
      )
    : items;

  const refresh = () => client.invalidateQueries({ queryKey: ["docs"] });

  const make = async (kind: "word" | "sheet" | "slides", from: Element) => {
    if (fixture) return;
    setBusy(true);
    try {
      const made = await docs.create(kind);
      await refresh();
      const full = fullOf(made.name);
      if (full) await openEditor(made, full, from);
      else openFile(made.ref, made.name);
    } catch (problem) {
      toast.error(
        problem instanceof Error ? problem.message : "Couldn't make it.",
      );
    } finally {
      setBusy(false);
    }
  };

  const upload = async (chosen: File[]) => {
    if (fixture || !chosen.length) return;
    setBusy(true);
    let last: Doc | null = null;
    for (const file of chosen) {
      if (!readable(file.name)) {
        toast.error(
          `${file.name}: Files keeps documents, sheets, slides, PDFs, pictures and text.`,
        );
        continue;
      }
      try {
        last = await docs.upload(file);
      } catch (problem) {
        toast.error(
          `${file.name}: ${problem instanceof Error ? problem.message : "couldn't be added."}`,
        );
      }
    }
    await refresh();
    setBusy(false);
    if (last && chosen.length === 1) openFile(last.ref, last.name);
  };

  const rename = async (item: Doc, name: string) => {
    setRenaming(null);
    if (!name.trim() || name.trim() === item.name) return;
    try {
      await docs.rename(item.id, name.trim());
      await refresh();
    } catch (problem) {
      toast.error(
        problem instanceof Error ? problem.message : "Couldn't rename it.",
      );
    }
  };

  const remove = async (item: Doc) => {
    if (
      !(await ask({
        title: `Delete “${item.name}”?`,
        text: "It can't be brought back.",
        confirm: "Delete",
        danger: true,
      }))
    )
      return;
    try {
      if (reader?.ref === item.ref) useUI.getState().set({ reader: null });
      await docs.remove(item.id);
      await refresh();
    } catch (problem) {
      toast.error(
        problem instanceof Error ? problem.message : "Couldn't delete it.",
      );
    }
  };

  return (
    <section
      className="files-page min-h-0 flex-1 overflow-y-auto bg-bg px-4 pt-2 pb-[max(24px,env(safe-area-inset-bottom))] lg:px-8 lg:pt-6"
      aria-label="Files"
      data-dropping={dropping || undefined}
      onDragOver={(event) => {
        if (!event.dataTransfer.types.includes("Files")) return;
        event.preventDefault();
        setDropping(true);
      }}
      onDragLeave={(event) => {
        if (event.currentTarget.contains(event.relatedTarget as Node)) return;
        setDropping(false);
      }}
      onDrop={(event) => {
        event.preventDefault();
        setDropping(false);
        void upload(Array.from(event.dataTransfer.files));
      }}
    >
      <div className="mx-auto max-w-4xl">
        <header className="mb-5">
          <h1 className="text-2xl font-medium tracking-tight">Files</h1>
          <p className="mt-1 text-sm text-fg-2">
            Documents, spreadsheets and presentations you make or keep here.
            They save themselves as you type, and download as Word, Excel or
            PowerPoint files.
          </p>
        </header>
        <div className="files-start">
          <div className="files-new" role="group" aria-label="Start a new file">
            {NEW.map(({ kind, label, Icon }) => (
              <button
                key={kind}
                type="button"
                className="files-new-card"
                data-kind={kind}
                disabled={busy}
                onClick={(event) =>
                  void make(kind, event.currentTarget.firstElementChild!)
                }
              >
                <span className="files-new-sheet" aria-hidden>
                  {kind === "slides" && model?.slides.length ? (
                    <SlideThumb file={DESIGN} model={model} at={0} />
                  ) : (
                    <Icon />
                  )}
                </span>
                <span className="files-new-label">{label}</span>
              </button>
            ))}
            <button
              type="button"
              className="files-new-card"
              data-kind="upload"
              disabled={busy}
              onClick={() => picker.current?.click()}
            >
              <span className="files-new-sheet" aria-hidden>
                <Upload />
              </span>
              <span className="files-new-label">Upload</span>
            </button>
            <input
              ref={picker}
              type="file"
              multiple
              hidden
              aria-label="Upload files"
              accept=".docx,.docm,.xlsx,.xlsm,.csv,.tsv,.pptx,.pptm,.pdf,.png,.jpg,.jpeg,.gif,.webp,.txt,.md,.json"
              onChange={(event) => {
                void upload(Array.from(event.target.files ?? []));
                event.target.value = "";
              }}
            />
          </div>
          {design && (
            <div className="files-design">
              <p>
                New presentations have the design of <b>{design.name}</b>
              </p>
              <span>
                <Button
                  size="sm"
                  variant="ghost"
                  onClick={() => void openFile(DESIGN, `${design.name}.pptx`)}
                >
                  See it
                </Button>
                <Button
                  size="sm"
                  variant="ghost"
                  onClick={() => void setDesign()}
                >
                  Stop using it
                </Button>
              </span>
            </div>
          )}
        </div>
        <div className="mt-7 mb-2 flex items-center justify-between gap-3">
          <h2 className="micro-label">Recent</h2>
          {items.length > 6 && (
            <label className="files-filter">
              <Search aria-hidden />
              <Input
                value={filter}
                onChange={(event) => setFilter(event.target.value)}
                placeholder="Find a file"
                aria-label="Find a file"
              />
            </label>
          )}
        </div>
        {!fixture && list.isPending ? (
          <Loading label="Loading your files…" />
        ) : !items.length ? (
          <p className="files-empty">
            Nothing here yet. Start one above, upload one, or keep a copy of any
            file you open (⋯ › Keep a copy in Files).
          </p>
        ) : (
          <ul className="files-list" aria-label="Your files">
            {shown.map((item) => {
              const { label, Icon } = KINDS[item.kind];
              const open = reader?.ref === item.ref;
              const full = fullOf(item.name);
              return (
                <li
                  key={item.id}
                  id={`file-${item.id}`}
                  className="files-row"
                  data-kind={item.kind}
                  data-open={open || undefined}
                >
                  <span className="files-icon" aria-hidden>
                    <Icon />
                  </span>
                  {renaming === item.id ? (
                    <Input
                      autoFocus
                      defaultValue={item.name}
                      aria-label={`New name for ${item.name}`}
                      className="files-rename"
                      onBlur={(event) => void rename(item, event.target.value)}
                      onKeyDown={(event) => {
                        if (event.key === "Enter")
                          void rename(item, event.currentTarget.value);
                        if (event.key === "Escape") setRenaming(null);
                      }}
                    />
                  ) : (
                    <button
                      type="button"
                      className="files-open"
                      aria-label={`Open ${item.name}`}
                      aria-current={open || undefined}
                      onClick={() => openFile(item.ref, item.name)}
                    >
                      <span className="files-name">{item.name}</span>
                      <span className="files-meta" data-parts>
                        <span>{label}</span>
                        <span>{` · ${when(item.updated_at)}`}</span>
                        <span>{` · ${fileSize(item.bytes)}`}</span>
                      </span>
                    </button>
                  )}
                  <DropdownMenu>
                    <DropdownMenuTrigger asChild>
                      <IconButton label={`More for ${item.name}`}>
                        <MoreHorizontal />
                      </IconButton>
                    </DropdownMenuTrigger>
                    <DropdownMenuContent align="end">
                      {full && (
                        <DropdownMenuItem
                          onSelect={() =>
                            void openEditor(
                              item,
                              full,
                              document.getElementById(`file-${item.id}`),
                            )
                          }
                        >
                          <AppWindow aria-hidden /> Open in {full.name}
                        </DropdownMenuItem>
                      )}
                      <DropdownMenuItem onSelect={() => setRenaming(item.id)}>
                        <Pencil aria-hidden /> Rename
                      </DropdownMenuItem>
                      <DropdownMenuItem asChild>
                        <a href={files.download(item.ref)} download={item.name}>
                          <Download aria-hidden /> Download
                        </a>
                      </DropdownMenuItem>
                      {item.kind === "slides" && (
                        <DropdownMenuItem
                          onSelect={() => void setDesign(item.ref)}
                        >
                          <Palette aria-hidden /> Use its design for new ones
                        </DropdownMenuItem>
                      )}
                      <DropdownMenuSeparator />
                      <DropdownMenuItem
                        variant="destructive"
                        onSelect={() => void remove(item)}
                      >
                        <Trash2 aria-hidden /> Delete
                      </DropdownMenuItem>
                    </DropdownMenuContent>
                  </DropdownMenu>
                </li>
              );
            })}
            {!shown.length && (
              <li className="files-empty">No file matches “{filter}”.</li>
            )}
          </ul>
        )}
        {dropping && (
          <p className="files-drop" role="status">
            Drop to add to Files
          </p>
        )}
      </div>
    </section>
  );
}

export default FilesPage;
