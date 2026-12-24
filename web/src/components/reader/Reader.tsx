import { Suspense, useEffect, useRef, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Copy,
  Download,
  FolderPlus,
  MessageSquareText,
  FileText,
  MoreHorizontal,
  RotateCcw,
  Save,
  X,
} from "lucide-react";
import { toast } from "sonner";
import { Guard } from "@/components/app/Guard";
import { SidePanel } from "@/components/app/SidePanel";
import { MeetingBody } from "@/components/meetings/MeetingBody";
import { IconButton } from "@/components/app/IconButton";
import { FileName } from "@/components/chat/AttachmentTile";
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
import { ApiError } from "@/lib/api";
import { ask } from "@/lib/ask";
import {
  askAboutFile,
  closeReader,
  docs,
  files,
  openFile,
  readerState,
  type FileModel,
} from "@/lib/files";
import { useUI } from "@/stores/ui";
import { DraftBody } from "./DraftBody";
import {
  CantShow,
  ICONS,
  ImageView,
  ModelView,
  PdfView,
  type Editor,
  type EditorProps,
} from "./views";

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

  const change: EditorProps["change"] = async (what) => {
    if (saving) return false;
    setSaving(true);
    try {
      if (dirty && editor.current) await editor.current.save();
      const fresh = await files.info(fileRef);
      const saved = await files.edit(fileRef, fresh.version, what);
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

  /** The model reads the file as it's saved: what's typed is saved first. */
  const askAbout = async () => {
    try {
      if (dirty && editor.current) {
        await editor.current.save();
        setDirty(false);
        await reload();
      }
      readerState.unsaved = false;
      askAboutFile({ ref: fileRef, name: file.name }, layout === "sheet");
    } catch (problem) {
      toast.error(
        problem instanceof Error ? problem.message : "Couldn't save the file.",
      );
    }
  };

  return (
    <div className="reader" data-slot="reader" data-layout={layout}>
      <div className="reader-bar">
        <span className="reader-name">
          <Icon aria-hidden />
          <span className="reader-title">
            <FileName name={file.name} className="" />
            <span
              className="reader-status"
              data-dirty={dirty || undefined}
              aria-live="polite"
            >
              {status}
            </span>
          </span>
        </span>
        <span className="flex flex-none items-center gap-1">
          <Button
            size="sm"
            variant="ghost"
            disabled={saving}
            aria-label={`Ask about ${file.name}, or have it changed`}
            onClick={() => void askAbout()}
          >
            <MessageSquareText aria-hidden />
            <span className="reader-label">Ask</span>
          </Button>
          {file.editable && (
            <Button
              size="sm"
              variant={dirty ? "default" : "ghost"}
              disabled={!dirty || saving}
              className="reader-save"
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
        <Guard of={model.data?.version ?? file.version} fallback={<CantShow />}>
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
              ) : (
                <ModelView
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
        </Guard>
      </div>
    </div>
  );
}

/** What's open: a file to read and change, or drafted changes to look at in it. */
function Opened({
  reader,
  layout,
}: {
  reader: NonNullable<ReturnType<typeof useUI.getState>["reader"]>;
  layout: "panel" | "sheet";
}) {
  return reader.ref.startsWith("recording:") ? (
    <MeetingBody
      key={reader.ref}
      id={reader.ref.slice("recording:".length)}
      name={reader.name}
      moment={reader.moment}
      layout={layout}
    />
  ) : reader.draft ? (
    <DraftBody
      key={reader.draft.id}
      fileRef={reader.ref}
      name={reader.name}
      draft={reader.draft}
      layout={layout}
    />
  ) : (
    <ReaderBody key={reader.ref} fileRef={reader.ref} layout={layout} />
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
      <Opened reader={shown} layout="panel" />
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
        onEscapeKeyDown={(event) => {
          // The row that finds words closes first.
          if (document.activeElement?.closest(".find-bar"))
            event.preventDefault();
        }}
      >
        <SheetTitle className="sr-only">{reader?.name ?? "File"}</SheetTitle>
        <SheetDescription className="sr-only">
          The file as it looks. Change it, save, and download your edited copy.
        </SheetDescription>
        {reader && <Opened reader={reader} layout="sheet" />}
      </SheetContent>
    </Sheet>
  );
}

export default ReaderPanel;
