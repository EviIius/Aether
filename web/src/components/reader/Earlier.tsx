import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { FormSheet } from "@/components/app/FormSheet";
import { when } from "@/components/files/when";
import { Button } from "@/components/ui/button";
import { Loading } from "@/components/ui/loading";
import type { FileInfo } from "@/lib/api";
import { fileSize } from "@/lib/file-kinds";
import { docs, openFile, type DocVersion } from "@/lib/files";

/** What a file in Files was before it was changed: to go back to, or to have as a file of its
 * own. What it is now is kept too, so going back can be taken back. */
export function Earlier({
  fileRef,
  open,
  from,
  onClose,
  settle,
  onRestored,
}: {
  fileRef: string;
  open: boolean;
  from: () => Element | null;
  onClose: () => void;
  /** Puts away what's typed and not saved yet. Gives the file's version then. */
  settle: () => Promise<string>;
  onRestored: (info: FileInfo) => Promise<void>;
}) {
  const client = useQueryClient();
  const [busy, setBusy] = useState(false);
  const versions = useQuery({
    queryKey: ["doc-versions", fileRef],
    queryFn: async () => {
      await settle();
      return docs.versions(fileRef);
    },
    enabled: open,
    gcTime: 0,
    retry: false,
  });

  const go = async (work: () => Promise<void>) => {
    if (busy) return;
    setBusy(true);
    try {
      await work();
      onClose();
      void client.invalidateQueries({ queryKey: ["docs"] });
    } catch (problem) {
      toast.error(
        problem instanceof Error ? problem.message : "That didn't work.",
      );
    } finally {
      setBusy(false);
    }
  };
  const restore = (one: DocVersion) =>
    go(async () => {
      const before = await settle();
      await onRestored(await docs.restore(fileRef, one.version));
      toast.success(`Restored: ${when(one.saved_at)}`, {
        id: "reader-saved",
        action: {
          label: "Undo",
          onClick: () =>
            void go(async () =>
              onRestored(await docs.restore(fileRef, before)),
            ),
        },
      });
    });
  const copy = (one: DocVersion) =>
    go(async () => {
      const made = await docs.copy(fileRef, one.version);
      await openFile(made.ref, made.name);
      toast.success(`Kept in Files as ${made.name}`, { id: "reader-kept" });
    });

  return (
    <FormSheet
      open={open}
      title="Earlier versions"
      description="Go back to how this file was, or open that as a file of its own."
      from={from}
      onClose={onClose}
    >
      {versions.isPending ? (
        <Loading label="Looking for earlier versions…" />
      ) : versions.isError ? (
        <p role="alert" className="look-problem">
          {versions.error instanceof Error
            ? versions.error.message
            : "The earlier versions couldn't be read."}
        </p>
      ) : versions.data.length ? (
        <ol className="earlier">
          {versions.data.map((one) => (
            <li key={one.version}>
              <span>
                <b>{when(one.saved_at)}</b>
                <small>{fileSize(one.bytes)}</small>
              </span>
              <Button
                type="button"
                size="sm"
                variant="ghost"
                disabled={busy}
                aria-label={`Open a copy of ${when(one.saved_at)}`}
                onClick={() => void copy(one)}
              >
                Open a copy
              </Button>
              <Button
                type="button"
                size="sm"
                variant="secondary"
                disabled={busy}
                aria-label={`Restore ${when(one.saved_at)}`}
                onClick={() => void restore(one)}
              >
                Restore
              </Button>
            </li>
          ))}
        </ol>
      ) : (
        <p className="earlier-none">
          There are none yet. Once you change this file, how it was before stays
          here.
        </p>
      )}
    </FormSheet>
  );
}
