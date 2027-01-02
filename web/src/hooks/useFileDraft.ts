import { useState } from "react";
import {
  keepPreviousData,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";
import { toast } from "sonner";
import { fileDrafts, goesOn, type FileDraft } from "@/lib/file-drafts";
import { readerState } from "@/lib/files";
import { useUI } from "@/stores/ui";

/** What can be done with a draft, from the card under the answer or from the reader, and
 * what has to be read again after it. */
export function useFileDraft(draft: FileDraft) {
  const query = useQueryClient();
  const [busy, setBusy] = useState(false);
  const act = async (work: () => Promise<FileDraft>) => {
    setBusy(true);
    try {
      const after = await work();
      query.setQueryData<FileDraft[]>(
        ["file-drafts", after.message_id],
        (all) => all?.map((one) => (one.id === after.id ? after : one)),
      );
      // Discarded, the one it went on from counts again.
      if (goesOn(after))
        void query.invalidateQueries({
          queryKey: ["file-drafts"],
          predicate: (one) => one.queryKey[1] !== after.message_id,
        });
      return after;
    } catch (error) {
      toast.error(
        error instanceof Error && error.message
          ? error.message
          : "Something went wrong. Try again.",
      );
      void query.invalidateQueries({
        queryKey: ["file-drafts", draft.message_id],
      });
      return null;
    } finally {
      setBusy(false);
      void query.invalidateQueries({ queryKey: ["inbox"] });
    }
  };
  /** The file itself is another one now, wherever it's listed or open. */
  const reread = () => {
    for (const key of [
      ["file-info", draft.ref],
      ["file-model", draft.ref],
      ["document-text"],
      ...(draft.ref.startsWith("doc:") ? [["docs"]] : []),
      ...(draft.ref.startsWith("library:") ? [["library"], ["project"]] : []),
      // An answer's own text was changed: it says so in its chat.
      ...(draft.ref.startsWith("answer:")
        ? [["chat"], ["meetings"], ["meeting"]]
        : []),
    ])
      void query.invalidateQueries({ queryKey: key });
  };
  /** Words typed into the file and not saved yet would be lost under the changes. */
  const typing = async () => {
    const open = useUI.getState().reader;
    if (!readerState.unsaved || open?.ref !== draft.ref) return false;
    if (await readerState.finish?.()) return false;
    toast.error(`Save your own changes to ${draft.filename} first.`);
    return true;
  };
  const change = async (work: () => Promise<FileDraft>) => {
    if (await typing()) return null;
    const after = await act(work);
    if (after) reread();
    return after;
  };
  return {
    busy,
    apply: (keep: number[]) => change(() => fileDrafts.apply(draft.id, keep)),
    /** As a new file in Files. The one it's of stays as it is. */
    saveNew: async (keep: number[]) => {
      const after = await act(() => fileDrafts.apply(draft.id, keep, true));
      if (after) void query.invalidateQueries({ queryKey: ["docs"] });
      return after;
    },
    undo: async () => {
      if (!draft.made) return change(() => fileDrafts.undo(draft.id));
      const after = await act(() => fileDrafts.undo(draft.id));
      if (after) void query.invalidateQueries({ queryKey: ["docs"] });
      return after;
    },
    dismiss: () => act(() => fileDrafts.dismiss(draft.id)),
    restore: () => act(() => fileDrafts.restore(draft.id)),
  };
}

/** The file as the kept changes would leave it, with what's different marked. `brief` is for the
 * card: of a spreadsheet only what its steps are about. */
export function useFilePreview(
  draft: FileDraft | undefined,
  keep: number[],
  enabled = true,
  brief = false,
) {
  const key = ["file-preview", draft?.id, draft?.updated_at, keep.join()];
  return useQuery({
    queryKey: brief ? [...key, "brief"] : key,
    queryFn: () => fileDrafts.preview(draft!.id, keep, brief),
    enabled: enabled && draft?.status === "pending",
    placeholderData: keepPreviousData,
    gcTime: 60_000,
    retry: false,
  });
}

/** What the kept steps on a picture or a PDF come to. All of them have been done already. */
export function useFileResult(draft: FileDraft, keep: number[]) {
  const whole = keep.length === draft.changes.length;
  const look = useQuery({
    queryKey: ["file-result", draft.id, draft.updated_at, keep.join()],
    queryFn: () => fileDrafts.result(draft.id, keep),
    enabled: draft.status === "pending" && !whole && keep.length > 0,
    placeholderData: keepPreviousData,
    gcTime: 60_000,
    retry: false,
  });
  return {
    result: (!whole && look.data) || draft.result!,
    /** It's still the one from before. */
    working: !whole && keep.length > 0 && (look.isFetching || look.isPending),
    failed: !whole && look.isError ? look.error : null,
  };
}
