import { useContext, useId, useState } from "react";
import {
  ArrowDownToLine,
  ChevronDown,
  Info,
  Share as ShareIcon,
  Undo2,
} from "lucide-react";
import { toast } from "sonner";
import { KINDS, kindOf } from "@/components/files/kinds";
import { Button } from "@/components/ui/button";
import { Collapsible, CollapsibleContent } from "@/components/ui/collapsible";
import { useFileDraft, useFileResult } from "@/hooks/useFileDraft";
import {
  sizeCopy,
  stepsCopy,
  type FileDraft,
  type FileResult,
} from "@/lib/file-drafts";
import { files, openFile } from "@/lib/files";
import { fetchFile, shareFile, sharesFiles } from "@/lib/share-file";
import { keepChange, leftOut, useLeftOut } from "@/stores/file-drafts";
import { useUI } from "@/stores/ui";
import { Breakable } from "./AnswerFiles";
import { Compare } from "./Compare";
import { Done, Tick } from "./FileDrafts";
import { LookOf, PAGE, WIDE } from "./looks";

/** What steps on a picture or a PDF come to (SPEC §F28): the result itself, the steps to leave
 * ticked or not, and where it goes. A file doesn't change before he says so. */
export function StepsCard({ draft }: { draft: FileDraft }) {
  const left = useLeftOut(leftOut(draft.id));
  const { busy, apply, saveNew, undo, dismiss, restore } = useFileDraft(draft);
  const look = useContext(LookOf);
  const pending = draft.status === "pending";
  const changes = draft.changes;
  const kept = changes
    .filter((change) => !left.includes(change.id))
    .map((change) => change.id);
  const { result, working, failed } = useFileResult(draft, kept);
  const applied = changes.filter((change) => change.applied).length;
  // Where it is now, once it's settled: the new file, or the one that was changed.
  const settled = draft.made || (draft.owned ? draft.ref : result.ref);
  const gone = !pending && !!draft.made && !draft.made_name;
  const [ref, name] = pending
    ? [result.ref, result.name]
    : [settled, draft.made_name || draft.filename];
  const beside = useUI((ui) => ui.reader?.ref === ref);
  const moved = pending && !!draft.went_on;
  const [open, setOpen] = useState(!moved);
  const [state, setState] = useState([draft.status, moved]);
  if (state[0] !== draft.status || state[1] !== moved) {
    setState([draft.status, moved]);
    setOpen(!moved);
  }
  const body = useId();
  const kind = draft.kind === "image" ? "image" : "pdf";
  const { Icon } = KINDS[kindOf(name)];
  if (draft.status === "dismissed")
    return (
      <p className="edit-note" data-state="dismissed">
        <span>Discarded the changes to {draft.filename}.</span>
        <button type="button" disabled={busy} onClick={() => void restore()}>
          Bring back
        </button>
      </p>
    );
  const show = () => void openFile(ref, name);
  const said = moved
    ? "Changed further below"
    : pending
      ? sizeCopy(result)
      : gone
        ? "It was in Files, and was deleted there"
        : draft.made
          ? "Saved to Files"
          : applied === changes.length
            ? `${stepsCopy(applied)} done`
            : `${applied} of ${stepsCopy(changes.length)} done`;
  return (
    <section
      className="edit-card steps-card"
      data-state={draft.status}
      data-slot="steps-card"
      data-kind={kind}
      aria-label={`${pending ? "Review" : "Edited"} ${name}`}
    >
      <header className="edit-head">
        <span className="files-icon edit-icon" data-kind={kind} aria-hidden>
          <Icon />
          {!pending && !gone && <Done />}
        </span>
        <span className="edit-title">
          <b>
            <Breakable name={name} />
          </b>
          <small aria-live="polite">{said}</small>
        </span>
        {pending && !moved ? (
          <Button
            variant="outline"
            size="sm"
            className="edit-look"
            aria-label={`Open ${name}`}
            onClick={show}
          >
            Open
          </Button>
        ) : (
          <button
            type="button"
            className="edit-fold"
            aria-expanded={open}
            aria-controls={body}
            aria-label={`${open ? "Hide" : "Show"} ${name}`}
            onClick={() => setOpen(!open)}
          >
            <ChevronDown aria-hidden />
          </button>
        )}
      </header>
      <Collapsible open={open}>
        <CollapsibleContent id={body} className="steps-body">
          {!gone &&
            (kind === "image" ? (
              <Compare
                after={
                  pending
                    ? look(kept.length ? result.ref : draft.ref, WIDE, {
                        v: draft.id,
                      })
                    : look(ref, WIDE)
                }
                before={
                  pending && kept.length
                    ? look(draft.ref, WIDE, { v: draft.id })
                    : undefined
                }
                width={result.width || 4}
                height={result.height || 3}
                still={!!result.still}
                clear={/\.(png|webp)$/i.test(result.name)}
                working={working}
                name={name}
                onOpen={show}
              />
            ) : (
              pending && (
                <Pages result={result} working={working} onOpen={show} />
              )
            ))}
          {result.note && (
            <p className="steps-note">
              <Info aria-hidden />
              {result.note}
            </p>
          )}
          {failed && (
            <p className="steps-note" role="alert">
              <Info aria-hidden />
              {failed.message}
            </p>
          )}
          <ol className="steps-list" aria-label="What was done">
            {changes.map((change) => {
              const on = pending ? kept.includes(change.id) : !!change.applied;
              return (
                <li key={change.id} data-kept={on || undefined}>
                  {pending && changes.length > 1 ? (
                    <label>
                      <Tick
                        checked={on}
                        onChange={(event) =>
                          keepChange(draft.id, change.id, event.target.checked)
                        }
                      />
                      <span>{change.text}</span>
                    </label>
                  ) : (
                    <p>
                      {change.text}
                      {!pending && !on && <small>Left out</small>}
                    </p>
                  )}
                </li>
              );
            })}
          </ol>
        </CollapsibleContent>
      </Collapsible>
      {open && (
        <footer className="edit-foot">
          {pending ? (
            <>
              <Button
                variant="ghost"
                disabled={busy}
                onClick={() => void dismiss()}
              >
                Discard
              </Button>
              <Take
                result={result}
                disabled={busy || working || !kept.length}
              />
              {draft.owned && result.same && (
                <Button
                  variant="outline"
                  className="steps-copy"
                  disabled={busy || !kept.length}
                  onClick={() => void saveNew(kept)}
                >
                  Save a copy
                </Button>
              )}
              <Button
                disabled={busy || !kept.length}
                onClick={() =>
                  void (draft.owned && result.same ? apply : saveNew)(kept)
                }
              >
                {draft.owned && result.same ? "Save" : "Save to Files"}
              </Button>
            </>
          ) : (
            <>
              {draft.undoable && (
                <Button
                  variant="ghost"
                  disabled={busy}
                  onClick={() => void undo()}
                >
                  <Undo2 aria-hidden />
                  {gone ? "Bring back" : "Undo"}
                </Button>
              )}
              {!gone && (
                <Take result={{ ...result, ref, name }} disabled={busy} />
              )}
              {!gone && !beside && (
                <Button variant="outline" onClick={show}>
                  Open
                </Button>
              )}
            </>
          )}
        </footer>
      )}
    </section>
  );
}

/** Takes the result along: on a phone into its own sheet, with "Save Image", elsewhere as a
 * download. */
function Take({ result, disabled }: { result: FileResult; disabled: boolean }) {
  const [sheet] = useState(() =>
    sharesFiles(result.count ? "application/pdf" : "image/jpeg"),
  );
  const url = files.download(result.ref);
  if (!sheet)
    return (
      <Button
        variant="outline"
        className="steps-take"
        asChild={!disabled}
        disabled={disabled}
      >
        {disabled ? (
          <ArrowDownToLine aria-label="Download" />
        ) : (
          <a
            href={url}
            download={result.name}
            aria-label={`Download ${result.name}`}
            title="Download"
          >
            <ArrowDownToLine aria-hidden />
          </a>
        )}
      </Button>
    );
  return (
    <Button
      variant="outline"
      className="steps-take"
      disabled={disabled}
      aria-label={`Share or save ${result.name}`}
      onPointerDown={() => void fetchFile(url, result.name).catch(() => {})}
      onClick={() =>
        void shareFile(url, result.name).then(
          (done) => {
            if (done === "again") toast("It's ready. Tap once more.");
          },
          () => toast.error("Couldn't get the file. Try again."),
        )
      }
    >
      <ShareIcon aria-hidden />
    </Button>
  );
}

/** The pages that are different or new, beside each other. */
function Pages({
  result,
  working,
  onOpen,
}: {
  result: FileResult;
  working: boolean;
  onOpen: () => void;
}) {
  const look = useContext(LookOf);
  const pages = result.pages ?? [];
  const rest = (result.count ?? 0) - pages.length;
  return (
    <ul
      className="steps-pages"
      aria-label="Pages that are different"
      aria-busy={working}
      data-working={working || undefined}
    >
      {pages.map((page) => (
        <li key={`${result.ref}:${page.n}`}>
          <button
            type="button"
            aria-label={`Open at page ${page.n}`}
            onClick={onOpen}
          >
            <img
              src={look(result.ref, PAGE, { page: page.n })}
              alt=""
              loading="lazy"
              draggable={false}
            />
          </button>
          <span>
            Page {page.n}
            <small>
              {page.was == null
                ? result.fresh
                  ? ""
                  : "new"
                : page.was !== page.n
                  ? `was ${page.was}`
                  : ""}
            </small>
          </span>
        </li>
      ))}
      {rest > 0 && (
        <li className="steps-rest">
          <span>
            {rest} more, as {rest === 1 ? "it was" : "they were"}
          </span>
        </li>
      )}
    </ul>
  );
}
