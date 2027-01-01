import {
  Suspense,
  useCallback,
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
} from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AppWindow,
  Copy,
  Download,
  FolderPlus,
  History,
  MessageSquareText,
  FileText,
  MoreHorizontal,
  Palette,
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
import { useSetDesign } from "@/components/files/design";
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
import { openEditor, useEditor } from "@/lib/craft";
import {
  askAboutFile,
  closeReader,
  DESIGN,
  docs,
  files,
  openFile,
  readerState,
  type FileModel,
} from "@/lib/files";
import { useUI } from "@/stores/ui";
import { DraftBody } from "./DraftBody";
import { Earlier } from "./Earlier";
import { forFile } from "./escape";
import { useKeeper } from "./keeper";
import {
  CantShow,
  ICONS,
  ImageView,
  ModelView,
  PdfView,
  type Editor,
  type EditorProps,
  type Onto,
} from "./views";

type Session = {
  /** The version the view was drawn from, the latest one, and all it has saved itself. */
  base: string;
  latest: string;
  mine: Set<string>;
  /** It was changed elsewhere so much that what's typed here can't go into it. */
  apart?: boolean;
};
const NOTHING: Session = { base: "", latest: "", mine: new Set() };

/** Aether's file reader: the file as it looks, editable where Aether can write it back. A file in
 * Files saves itself, and what it was before is there to go back to (Earlier.tsx). Of others the
 * original is never changed: Save keeps an edited copy, which Download gives. */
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
  const [looking, setLooking] = useState(false);
  const more = useRef<HTMLButtonElement>(null);
  const setDesign = useSetDesign();
  const editor = useRef<Editor | null>(null);
  const info = useQuery({
    queryKey: ["file-info", fileRef],
    queryFn: () => files.info(fileRef),
    retry: false,
  });
  const kind = info.data?.kind;
  const full = useEditor(
    fileRef !== DESIGN && info.data?.editable ? info.data.name : undefined,
  );
  const modelled =
    kind === "word" || kind === "sheet" || kind === "slides" || kind === "text";
  /** In Files: it saves itself. */
  const own = fileRef.startsWith("doc:") && modelled;
  const model = useQuery({
    queryKey: ["file-model", fileRef],
    queryFn: () => files.model<FileModel>(fileRef),
    enabled: modelled,
    retry: false,
    // It's asked for again when the file is known to be another one.
    ...(own && {
      staleTime: Infinity,
      refetchOnWindowFocus: false,
      refetchOnReconnect: false,
    }),
  });
  const { refetch } = model;

  // What the view is drawn from. It goes on being that after its own saves, so that typing, its
  // undo and a phone's keyboard aren't disturbed; only a workbook comes again, worked out.
  const [drawn, setDrawn] = useState<{ times: number; model: FileModel }>();
  const session = useRef(NOTHING);
  const draw = useCallback((model: FileModel) => {
    const { version } = model;
    const mine = new Set([version]);
    session.current = { base: version, latest: version, mine };
    setDrawn((old) => ({ times: (old?.times ?? 0) + 1, model }));
  }, []);
  useLayoutEffect(() => {
    const fresh = model.data;
    if (!fresh) return;
    if (!own || !session.current.mine.has(fresh.version)) draw(fresh);
    else if (fresh.kind === "sheet")
      setDrawn((old) => old && { ...old, model: fresh });
  }, [model.data, own, draw]);
  /** The file is another one now, and nothing that's typed here goes into it. */
  const again = async () => {
    keeper.forget();
    session.current = NOTHING;
    const { data } = await refetch();
    // The same as what was opened, it doesn't come as anything new.
    if (data && session.current === NOTHING) draw(data);
  };

  const { keeper, state: keeping } = useKeeper(async (last) => {
    const open = session.current;
    const view = editor.current;
    if (!view || !open.base) return true;
    if (open.apart) throw new Error();
    const onto = { version: open.latest, base: open.base, last };
    const all = last || !view.typing?.();
    let saved: FileInfo | null;
    try {
      saved = await view.save(onto);
    } catch (problem) {
      if (!(problem instanceof ApiError) || problem.code !== "file_changed") {
        if (keeping !== "failed")
          toast.error(
            problem instanceof ApiError
              ? problem.message
              : "No connection. What you type is kept here and saved as soon as there is one.",
            { id: "reader-saved" },
          );
        throw problem;
      }
      saved = await changedElsewhere(onto);
    }
    if (!saved || session.current !== open) return all;
    open.latest = saved.version;
    open.mine.add(saved.version);
    client.setQueryData(["file-info", fileRef], saved);
    void client.invalidateQueries({ queryKey: ["docs"] });
    if (saved.kind === "sheet") void refetch();
    return all;
  }, own);

  /** Somebody else saved it, on another device or a model he let do it: his, or theirs. */
  const changedElsewhere = async (onto: Onto) => {
    const mine = await ask({
      title: "This file was changed somewhere else",
      text: "Keep what you have here, or take the other one? Both stay under Earlier versions.",
      confirm: "Keep mine",
      other: "Take the other",
    });
    const { version } = await files.info(fileRef);
    let saved: FileInfo | null | undefined;
    try {
      saved = await editor.current?.save({ ...onto, version, over: true });
    } catch (problem) {
      const apart =
        problem instanceof ApiError && problem.code === "file_changed";
      session.current.apart = apart;
      if (apart)
        toast.error(
          "The file is too different by now to put yours into it. Copy what you need before you close it.",
          { id: "reader-saved", duration: 20_000 },
        );
      throw problem;
    }
    if (mine) return saved ?? null;
    if (saved) await docs.restore(fileRef, version);
    await again();
    return null;
  };

  // Come back to on this device after another one changed it, it's drawn anew.
  const known = info.data?.version;
  useEffect(() => {
    const { base, mine } = session.current;
    if (!own || !known || !base || mine.has(known)) return;
    if (!readerState.unsaved) void refetch();
  }, [own, known, refetch]);

  // What's kept to be drawn at once the next time is what was opened, not what it is by now.
  useEffect(
    () => () => {
      if (session.current.mine.size > 1)
        client.removeQueries({ queryKey: ["file-model", fileRef] });
    },
    [client, fileRef],
  );

  const unsaved = own ? keeping === "saving" || keeping === "failed" : dirty;
  useEffect(() => {
    readerState.unsaved = unsaved;
    readerState.finish = own ? () => keeper.flush(true) : null;
    return () => {
      readerState.unsaved = false;
      readerState.finish = null;
    };
  }, [unsaved, own, keeper]);

  useEffect(() => {
    if (!unsaved) return;
    const warn = (event: BeforeUnloadEvent) => {
      if (own) void keeper.flush(true);
      if (!own || keeping === "failed") event.preventDefault();
    };
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [unsaved, own, keeper, keeping]);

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

  /** What the view was drawn from, where he saves it himself. */
  const plain = () => ({ version: model.data?.version ?? known ?? "" });
  const save = async () => {
    if (own) return void keeper.flush(true);
    if (!editor.current || saving) return;
    setSaving(true);
    try {
      const saved = await editor.current.save(plain());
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
  /** What's typed is in the file by then, or this fails. */
  const settled = async () => {
    if (own) {
      if (!(await keeper.flush(true)))
        throw new Error(
          "What you typed isn't saved yet. Try again in a moment.",
        );
    } else if (dirty && editor.current) {
      await editor.current.save(plain());
      setDirty(false);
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
      await settled();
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
    onDirty: own ? () => keeper.touch() : setDirty,
    register: (value: Editor | null) => {
      editor.current = value;
    },
    change,
  };
  const status = saving
    ? "Saving…"
    : own && keeping
      ? { saving: "Saving…", saved: "Saved", failed: "Not saved yet" }[keeping]
      : dirty
        ? "Unsaved changes"
        : file.owned
          ? "In Files"
          : file.edited
            ? "Your edited copy"
            : file.editable
              ? "Original"
              : fileRef === DESIGN
                ? "What new presentations look like"
                : "View only";
  const keep = async () => {
    try {
      await settled();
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

  /** Has new presentations look like this one. */
  const useIts = async () => {
    try {
      if (own) await settled();
      await setDesign(fileRef);
    } catch (problem) {
      toast.error((problem as Error).message);
    }
  };

  /** The model reads the file as it's saved: what's typed is saved first. */
  const askAbout = async () => {
    try {
      const changed = !own && dirty;
      await settled();
      if (changed) await reload();
      readerState.unsaved = false;
      askAboutFile({ ref: fileRef, name: file.name }, layout === "sheet");
    } catch (problem) {
      toast.error(
        problem instanceof Error ? problem.message : "Couldn't save the file.",
      );
    }
  };

  /** In its full editor, over everything else. What's typed here goes along. */
  const toEditor = async (from: Element | null) => {
    if (!full) return;
    try {
      const changed = !own && dirty;
      await settled();
      if (changed) await reload();
      readerState.unsaved = false;
      await openEditor({ ref: fileRef, name: file.name }, full, from);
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
              data-dirty={(own ? keeping === "failed" : dirty) || undefined}
              // That it's saved, over and over while he types, is only there to be seen.
              aria-live={own && keeping !== "failed" ? "off" : "polite"}
            >
              {status}
            </span>
          </span>
        </span>
        <span className="flex flex-none items-center gap-1">
          {fileRef !== DESIGN && (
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
          )}
          {file.editable && !own && (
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
          {full && (
            <Button
              size="sm"
              variant="ghost"
              disabled={saving}
              aria-label={`Open in ${full.name}, the full editor`}
              title={`Open in ${full.name}, the full editor`}
              onClick={(event) =>
                void toEditor(event.currentTarget.closest(".reader"))
              }
            >
              <AppWindow aria-hidden />
              <span className="reader-label">{full.name}</span>
            </Button>
          )}
          <Button size="sm" variant="ghost" asChild>
            <a
              href={files.download(fileRef)}
              download={file.download}
              aria-label={`Download ${file.download}`}
              onClick={(event) => {
                if (!own || !unsaved) return;
                // What he typed a moment ago is in it too.
                event.preventDefault();
                const link = event.currentTarget.cloneNode() as HTMLElement;
                void settled().then(
                  () => link.click(),
                  (problem: Error) => toast.error(problem.message),
                );
              }}
            >
              <Download aria-hidden />
              <span className="reader-label">Download</span>
            </a>
          </Button>
          <DropdownMenu>
            <DropdownMenuTrigger asChild>
              <IconButton ref={more} label="More for this file">
                <MoreHorizontal />
              </IconButton>
            </DropdownMenuTrigger>
            <DropdownMenuContent align="end">
              {!file.owned && (
                <DropdownMenuItem onSelect={() => void keep()}>
                  <FolderPlus aria-hidden /> Keep a copy in Files
                </DropdownMenuItem>
              )}
              {!file.owned && file.editable && (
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
              {fileRef.startsWith("doc:") && (
                <DropdownMenuItem onSelect={() => setLooking(true)}>
                  <History aria-hidden /> Earlier versions
                </DropdownMenuItem>
              )}
              {file.kind === "slides" && fileRef !== DESIGN && (
                <DropdownMenuItem onSelect={() => void useIts()}>
                  <Palette aria-hidden /> Use its design for new ones
                </DropdownMenuItem>
              )}
            </DropdownMenuContent>
          </DropdownMenu>
          <IconButton label="Close the file" onClick={() => void closeReader()}>
            <X />
          </IconButton>
        </span>
      </div>
      {/* While rows or slides come and go nothing is typed that would be lost with them. */}
      <div className="reader-page" data-kind={file.kind} inert={own && saving}>
        <Guard of={drawn?.times ?? file.version} fallback={<CantShow />}>
          <Suspense fallback={<Loading label="Opening the file…" />}>
            {modelled ? (
              model.isPending ? (
                <Loading label="Laying out the file…" />
              ) : model.isError || !drawn ? (
                <p className="p-5 text-sm text-fg-2" role="alert">
                  {model.error instanceof Error
                    ? model.error.message
                    : "This file couldn't be read."}
                </p>
              ) : (
                <ModelView key={drawn.times} {...props} model={drawn.model} />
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
      {fileRef.startsWith("doc:") && (
        <Earlier
          fileRef={fileRef}
          open={looking}
          from={() => more.current}
          onClose={() => setLooking(false)}
          settle={async () => {
            await settled();
            return own ? session.current.latest : file.version;
          }}
          onRestored={async (info) => {
            client.setQueryData(["file-info", fileRef], info);
            if (own) await again();
          }}
        />
      )}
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
          // In the file it ends what's being done there, and closes a panel of tools.
          const at = document.activeElement?.closest(".reader-page");
          if (!at && !document.querySelector(".word-panel")) return;
          event.preventDefault();
          forFile.add(event);
        }}
      >
        <SheetTitle className="sr-only">{reader?.name ?? "File"}</SheetTitle>
        <SheetDescription className="sr-only">
          The file as it looks, to read and to change.
        </SheetDescription>
        {reader && <Opened reader={reader} layout="sheet" />}
      </SheetContent>
    </Sheet>
  );
}

export default ReaderPanel;
