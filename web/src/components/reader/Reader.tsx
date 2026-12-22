import { lazy, Suspense, useEffect, useRef, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Copy,
  Download,
  FileSpreadsheet,
  FolderPlus,
  FileText,
  FileType2,
  Image as ImageIcon,
  MoreHorizontal,
  Presentation,
  RotateCcw,
  Save,
  X,
} from "lucide-react";
import { toast } from "sonner";
import { SidePanel } from "@/components/app/SidePanel";
import { IconButton } from "@/components/app/IconButton";
import { Button } from "@/components/ui/button";
import { Loading } from "@/components/ui/loading";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetTitle,
} from "@/components/ui/sheet";
import { ApiError, type FileInfo } from "@/lib/api";
import { ask } from "@/lib/ask";
import {
  closeReader,
  docs,
  files,
  openFile,
  readerState,
  type FileModel,
  type SlideOp,
} from "@/lib/files";
import { useUI } from "@/stores/ui";

const WordView = lazy(() => import("./WordView"));
const SheetView = lazy(() => import("./SheetView"));
const SlidesView = lazy(() => import("./SlidesView"));
const TextView = lazy(() => import("./TextView"));
const ImageView = lazy(() => import("./ImageView"));
const PdfView = lazy(() => import("./PdfView"));

/** What each editor hands the reader: how to save what's changed. */
export type Editor = {
  /** Saves the changes; the reader then reloads the file. */
  save: () => Promise<FileInfo | null>;
};

export type EditorProps<T = FileModel> = {
  ref_: string;
  info: FileInfo;
  model: T;
  /** Something changed that isn't saved yet. */
  onDirty: (dirty: boolean) => void;
  register: (editor: Editor | null) => void;
  /** Saves what's typed, then changes the file's structure (slides added, removed, moved). */
  change: (ops: SlideOp[]) => Promise<boolean>;
};

const ICONS = {
  word: FileText,
  sheet: FileSpreadsheet,
  slides: Presentation,
  pdf: FileType2,
  image: ImageIcon,
  text: FileText,
  other: FileText,
};

/** Aether's file reader: the file as it looks, editable where Aether can write it back,
 * with Save, Download and Back to original. The original is never changed; saving keeps an
 * edited copy that Download gives. */
export function ReaderBody({
  fileRef,
  layout = "panel",
}: {
  fileRef: string;
  layout?: "panel" | "sheet";
}) {
  const client = useQueryClient();
  const [dirty, setDirty] = useState(false);
  const [saving, setSaving] = useState(false);
  const editor = useRef<Editor | null>(null);
  const info = useQuery({
    queryKey: ["file-info", fileRef],
    queryFn: () => files.info(fileRef),
    retry: false,
  });
  const kind = info.data?.kind;
  const modelled =
    kind === "word" || kind === "sheet" || kind === "slides" || kind === "text";
  const model = useQuery({
    queryKey: ["file-model", fileRef],
    queryFn: () => files.model<FileModel>(fileRef),
    enabled: modelled,
    retry: false,
  });

  useEffect(() => {
    readerState.unsaved = dirty;
    return () => {
      readerState.unsaved = false;
    };
  }, [dirty]);

  useEffect(() => {
    if (!dirty) return;
    const warn = (event: BeforeUnloadEvent) => event.preventDefault();
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [dirty]);

  const reload = async () => {
    await Promise.all([
      client.invalidateQueries({ queryKey: ["file-info", fileRef] }),
      client.invalidateQueries({ queryKey: ["file-model", fileRef] }),
      // A file in Files shows when it was last changed.
      fileRef.startsWith("doc:")
        ? client.invalidateQueries({ queryKey: ["docs"] })
        : undefined,
    ]);
  };

  const save = async () => {
    if (!editor.current || saving) return;
    setSaving(true);
    try {
      const saved = await editor.current.save();
      if (saved) {
        setDirty(false);
        client.setQueryData(["file-info", fileRef], saved);
        await reload();
        toast.success(
          saved.owned ? "Saved." : "Saved. Download gives your edited copy.",
          { id: "reader-saved" },
        );
      }
    } catch (problem) {
      toast.error(
        problem instanceof ApiError || problem instanceof Error
          ? problem.message
          : "Couldn't save the file.",
      );
      if (problem instanceof ApiError && problem.code === "file_changed")
        await reload();
    } finally {
      setSaving(false);
    }
  };

  useEffect(() => {
    const keys = (event: KeyboardEvent) => {
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "s") {
        event.preventDefault();
        void save();
      }
    };
    window.addEventListener("keydown", keys);
    return () => window.removeEventListener("keydown", keys);
  });

  const change = async (ops: SlideOp[]) => {
    if (saving) return false;
    setSaving(true);
    try {
      if (dirty && editor.current) await editor.current.save();
      const fresh = await files.info(fileRef);
      const saved = await files.edit(fileRef, fresh.version, { ops });
      setDirty(false);
      client.setQueryData(["file-info", fileRef], saved);
      await reload();
      return true;
    } catch (problem) {
      toast.error(
        problem instanceof Error
          ? problem.message
          : "Couldn't change the file.",
      );
      await reload();
      return false;
    } finally {
      setSaving(false);
    }
  };

  const revert = async () => {
    if (
      !(await ask({
        title: "Go back to the original?",
        text: "Your edited copy is removed and can't be brought back.",
        confirm: "Go back",
        danger: true,
      }))
    )
      return;
    await files.revert(fileRef);
    setDirty(false);
    await reload();
  };

  if (info.isPending) return <Loading label="Opening the file…" />;
  if (info.isError || !info.data)
    return (
      <p className="p-5 text-sm text-fg-2" role="alert">
        {info.error instanceof Error
          ? info.error.message
          : "This file couldn't be opened."}
      </p>
    );
  const file = info.data;
  const Icon = ICONS[file.kind] ?? FileText;
  const props = {
    ref_: fileRef,
    info: file,
    onDirty: setDirty,
    register: (value: Editor | null) => {
      editor.current = value;
    },
    change,
  };
  const status = saving
    ? "Saving…"
    : dirty
      ? "Unsaved changes"
      : file.owned
        ? "In Files"
        : file.edited
          ? "Your edited copy"
          : file.editable
            ? "Original"
            : "View only";
  const keep = async () => {
    try {
      if (dirty && editor.current) {
        await editor.current.save();
        setDirty(false);
      }
      const copy = await docs.copy(fileRef);
      void client.invalidateQueries({ queryKey: ["docs"] });
      openFile(copy.ref, copy.name);
      toast.success(`Kept in Files as ${copy.name}`, { id: "reader-kept" });
    } catch (problem) {
      toast.error(
        problem instanceof Error ? problem.message : "Couldn't keep a copy.",
      );
    }
  };

  return (
    <div className="reader" data-slot="reader" data-layout={layout}>
      <div className="reader-bar">
        <span className="reader-name">
          <Icon aria-hidden />
          <span className="truncate" title={file.name}>
            {file.name}
          </span>
          <span
            className="reader-status"
            data-dirty={dirty || undefined}
            aria-live="polite"
          >
            {status}
          </span>
        </span>
        <span className="flex flex-none items-center gap-1">
          {file.editable && (
            <Button
              size="sm"
              variant={dirty ? "default" : "ghost"}
              disabled={!dirty || saving}
              onClick={() => void save()}
            >
              <Save aria-hidden />
              <span className="reader-label">Save</span>
            </Button>
          )}
          <Button size="sm" variant="ghost" asChild>
            <a
              href={files.download(fileRef)}
              download={file.download}
              aria-label={`Download ${file.download}`}
            >
              <Download aria-hidden />
              <span className="reader-label">Download</span>
            </a>
          </Button>
          <DropdownMenu>
            <DropdownMenuTrigger asChild>
              <IconButton label="More for this file">
                <MoreHorizontal />
              </IconButton>
            </DropdownMenuTrigger>
            <DropdownMenuContent align="end">
              {!file.owned && (
                <DropdownMenuItem onSelect={() => void keep()}>
                  <FolderPlus aria-hidden /> Keep a copy in Files
                </DropdownMenuItem>
              )}
              {!file.owned && (
                <DropdownMenuItem
                  disabled={!file.edited}
                  onSelect={() => void revert()}
                >
                  <RotateCcw aria-hidden /> Back to the original
                </DropdownMenuItem>
              )}
              {file.owned && (
                <DropdownMenuItem onSelect={() => void keep()}>
                  <Copy aria-hidden /> Make a copy
                </DropdownMenuItem>
              )}
            </DropdownMenuContent>
          </DropdownMenu>
          <IconButton label="Close the file" onClick={() => void closeReader()}>
            <X />
          </IconButton>
        </span>
      </div>
      <div className="reader-page" data-kind={file.kind}>
        <Suspense fallback={<Loading label="Opening the file…" />}>
          {modelled ? (
            model.isPending ? (
              <Loading label="Laying out the file…" />
            ) : model.isError || !model.data ? (
              <p className="p-5 text-sm text-fg-2" role="alert">
                {model.error instanceof Error
                  ? model.error.message
                  : "This file couldn't be read."}
              </p>
            ) : model.data.kind === "word" ? (
              <WordView
                key={model.data.version}
                {...props}
                model={model.data}
              />
            ) : model.data.kind === "sheet" ? (
              <SheetView
                key={model.data.version}
                {...props}
                model={model.data}
              />
            ) : model.data.kind === "slides" ? (
              <SlidesView
                key={model.data.version}
                {...props}
                model={model.data}
              />
            ) : (
              <TextView
                key={model.data.version}
                {...props}
                model={model.data}
              />
            )
          ) : file.kind === "pdf" ? (
            <PdfView key={file.version} {...props} model={null} />
          ) : file.kind === "image" ? (
            <ImageView key={file.version} {...props} model={null} />
          ) : (
            <p className="p-5 text-sm text-fg-2">
              Aether can't show this kind of file yet. Download it to open it.
            </p>
          )}
        </Suspense>
      </div>
    </div>
  );
}

/** The reader beside the chat on a computer. */
export function ReaderPanel({ closing = false }: { closing?: boolean }) {
  const reader = useUI((ui) => ui.reader);
  const [last, setLast] = useState(reader);
  if (reader && reader !== last) setLast(reader);
  const shown = reader ?? last;
  if (!shown) return null;
  return (
    <SidePanel
      label="File"
      title={shown.name}
      closeLabel="Close the file"
      onClose={() => void closeReader()}
      widthKey="aether-reader-panel-w"
      share={0.55}
      closing={closing}
      slot="reader-panel"
      head={false}
    >
      <ReaderBody key={shown.ref} fileRef={shown.ref} />
    </SidePanel>
  );
}

/** The reader on a phone or a narrow window: the whole screen. */
export function ReaderSheet() {
  const reader = useUI((ui) => ui.reader);
  return (
    <Sheet open={!!reader} onOpenChange={(open) => !open && void closeReader()}>
      <SheetContent
        showCloseButton={false}
        className="reader-sheet w-full max-w-none gap-0 p-0 sm:max-w-3xl"
        aria-describedby={undefined}
      >
        <SheetTitle className="sr-only">{reader?.name ?? "File"}</SheetTitle>
        <SheetDescription className="sr-only">
          The file as it looks. Change it, save, and download your edited copy.
        </SheetDescription>
        {reader && (
          <ReaderBody key={reader.ref} fileRef={reader.ref} layout="sheet" />
        )}
      </SheetContent>
    </Sheet>
  );
}

export default ReaderPanel;
