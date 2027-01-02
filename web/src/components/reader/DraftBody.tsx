import { Suspense, useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { ChevronDown, ChevronUp, X } from "lucide-react";
import { toast } from "sonner";
import { Guard } from "@/components/app/Guard";
import { IconButton } from "@/components/app/IconButton";
import { Tick } from "@/components/chat/FileDrafts";
import { FileName } from "@/components/chat/AttachmentTile";
import { Button } from "@/components/ui/button";
import { Loading } from "@/components/ui/loading";
import { useFileDraft, useFilePreview } from "@/hooks/useFileDraft";
import {
  changesCopy,
  fileDrafts,
  named,
  spoken,
  type FileDraft,
} from "@/lib/file-drafts";
import { closeReader, type FileModel, type ReaderDraft } from "@/lib/files";
import { keepChange, leftOut, useLeftOut } from "@/stores/file-drafts";
import { useUI } from "@/stores/ui";
import type { Marks } from "./marks";
import { CantShow, ICONS, ModelView } from "./views";

const nothing = () => {};

/** Drafted changes in the file itself: it's drawn as they'd leave it, with what's new and
 * what goes marked. Step from one to the next, untick what shouldn't happen, and apply the
 * rest. The card under the answer has the same ticks. */
export function DraftBody({
  fileRef,
  name,
  draft: opened,
  layout = "panel",
}: {
  fileRef: string;
  name: string;
  draft: ReaderDraft;
  layout?: "panel" | "sheet";
}) {
  const drafts = useQuery({
    queryKey: ["file-drafts", opened.message],
    queryFn: () => fileDrafts.of(opened.message),
  });
  const draft = drafts.data?.find((one) => one.id === opened.id);
  const over = !!draft && draft.status !== "pending";
  // Applied or discarded (here or on the card), it's the file itself again, or the new one.
  const [ref, called] = draft?.made
    ? [draft.made, draft.made_name || name]
    : [fileRef, draft?.filename ?? name];
  useEffect(() => {
    if (over && useUI.getState().reader?.draft?.id === opened.id)
      useUI.getState().set({ reader: { ref, name: called } });
  }, [over, opened.id, ref, called]);
  if (!draft)
    return drafts.isPending ? (
      <Loading label="Opening the file…" />
    ) : (
      <p className="p-5 text-sm text-fg-2" role="alert">
        These changes no longer exist.
      </p>
    );
  return <Draft key={opened.at} draft={draft} at={opened.at} layout={layout} />;
}

function Draft({
  draft,
  at: first,
  layout,
}: {
  draft: FileDraft;
  /** The change to begin with. */
  at?: number;
  layout: "panel" | "sheet";
}) {
  const left = useLeftOut(leftOut(draft.id));
  const { busy, apply, saveNew, undo } = useFileDraft(draft);
  const fresh = draft.result?.fresh ? draft.result.name : "";
  const changes = draft.changes;
  const [at, setAt] = useState(first ?? changes[0]?.id);
  const index = Math.max(
    0,
    changes.findIndex((change) => change.id === at),
  );
  const current = changes[index];
  const kept = changes
    .map((change) => change.id)
    .filter((id) => !left.includes(id));
  const look = useFilePreview(draft, kept);
  const Icon = ICONS[draft.kind];
  const go = (step: number) =>
    setAt(changes[(index + step + changes.length) % changes.length]?.id);
  const marks: Marks | undefined = look.data && {
    preview: look.data,
    at: current?.id,
  };
  const model = look.data?.model as unknown as FileModel | undefined;
  const applyAll = async () => {
    const after = await (fresh ? saveNew : apply)(kept);
    const said = fresh ? "Saved to Files" : changesCopy(kept.length);
    if (after)
      toast.success(fresh ? said : `${said} applied`, {
        id: "draft-applied",
        action: { label: "Undo", onClick: () => void undo() },
      });
  };
  return (
    <div className="reader" data-slot="reader" data-layout={layout} data-draft>
      <div className="reader-bar">
        <span className="reader-name">
          <Icon aria-hidden />
          <span className="reader-title">
            <FileName name={fresh || draft.filename} className="" />
            <span className="reader-status" data-draft>
              {fresh ? "Not saved yet" : "Not applied yet"}
            </span>
          </span>
        </span>
        <IconButton label="Close the file" onClick={() => void closeReader()}>
          <X />
        </IconButton>
      </div>
      <div className="reader-page" data-kind={draft.kind}>
        {look.isError ? (
          <p className="p-5 text-sm text-fg-2" role="alert">
            {look.error instanceof Error
              ? look.error.message
              : "This file couldn't be opened."}
          </p>
        ) : !model || !marks ? (
          <Loading label="Opening the file…" />
        ) : (
          <Guard of={model.version} fallback={<CantShow />}>
            <Suspense fallback={<Loading label="Opening the file…" />}>
              <ModelView
                ref_={draft.ref}
                info={model.file}
                model={model}
                marks={marks}
                onDirty={nothing}
                register={nothing}
                change={async () => false}
              />
            </Suspense>
          </Guard>
        )}
      </div>
      <footer className="draft-bar" aria-label="Drafted changes">
        {current && (
          <label className="draft-one">
            <Tick
              checked={!left.includes(current.id)}
              aria-label={spoken(current)}
              onChange={(event) =>
                keepChange(draft.id, current.id, event.target.checked, changes)
              }
            />
            <span>
              <b>{named(current)}</b>
              <small aria-live="polite">
                {index + 1} of {changes.length}
              </small>
            </span>
          </label>
        )}
        {changes.length > 1 && (
          <span className="draft-steps">
            <IconButton label="Previous change" onClick={() => go(-1)}>
              <ChevronUp />
            </IconButton>
            <IconButton label="Next change" onClick={() => go(1)}>
              <ChevronDown />
            </IconButton>
          </span>
        )}
        {draft.went_on ? (
          <small className="draft-on">Changed further below</small>
        ) : fresh ? (
          <Button
            disabled={busy || !kept.length}
            onClick={() => void applyAll()}
          >
            <span>
              Save<span className="draft-more"> to Files</span>
            </span>
          </Button>
        ) : (
          <Button
            disabled={busy || !kept.length}
            aria-label={`Apply ${changesCopy(kept.length)}`}
            onClick={() => void applyAll()}
          >
            <span>
              Apply {kept.length || ""}
              <span className="draft-more">
                {kept.length === 1 ? " change" : " changes"}
              </span>
            </span>
          </Button>
        )}
      </footer>
    </div>
  );
}
