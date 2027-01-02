import { useEffect, useId, useLayoutEffect, useRef, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { ArrowDownToLine, ArrowRight, ChevronDown, Undo2 } from "lucide-react";
import { Breakable } from "@/components/chat/AnswerFiles";
import { KINDS, kindOf } from "@/components/files/kinds";
import { Button } from "@/components/ui/button";
import { Collapsible, CollapsibleContent } from "@/components/ui/collapsible";
import { useAnswerCards } from "@/hooks/useAnswerCards";
import { useFileDraft, useFilePreview } from "@/hooks/useFileDraft";
import {
  about,
  changesCopy,
  clipped,
  fileDrafts,
  numeric,
  rowsOf,
  spoken,
  type FileCell,
  type FileChange,
  type FileDraft,
  type FilePiece,
  type RowsTable,
} from "@/lib/file-drafts";
import { files, openFile } from "@/lib/files";
import {
  keepChange,
  leaveOut,
  leftOut,
  useLeftOut,
} from "@/stores/file-drafts";
import { useUI } from "@/stores/ui";
import { StepsCard } from "./StepsCard";

/** Changes, results and new rows shown before "Show all". */
const FIRST = 8;
const RESULTS = 3;
const ROWS = 6;
/** Words of a new or removed paragraph before "Show all of it". */
const LONG = 420;

/** What an answer drafted for Jake's files, one card for each file: every change with what
 * goes and what comes, to leave ticked or not. Only Apply changes the file. It comes under
 * the answer once that's written, so nothing moves while he reads. */
export function FileDrafts({
  messageId,
  made,
  live = false,
  preview,
}: {
  messageId: string;
  /** How often the answer drafted changes: more of them, and the card is read again. */
  made: number;
  live?: boolean;
  /** Only for /design: drafts instead of asking the server. */
  preview?: FileDraft[];
}) {
  const { cards, around } = useAnswerCards(
    ["file-drafts", messageId],
    () => fileDrafts.of(messageId),
    { made, live, preview },
  );
  // The card that steps of this answer went on from says so.
  const client = useQueryClient();
  const came = !!around["data-arrives"] && cards.some((draft) => draft.result);
  useEffect(() => {
    if (came)
      void client.invalidateQueries({
        queryKey: ["file-drafts"],
        predicate: (query) => query.queryKey[1] !== messageId,
      });
  }, [came, client, messageId]);
  if (!cards.length) return null;
  return (
    <div {...around}>
      {cards.map((draft) =>
        draft.result ? (
          <StepsCard key={draft.id} draft={draft} />
        ) : (
          <DraftCard key={draft.id} draft={draft} />
        ),
      )}
    </div>
  );
}

function DraftCard({ draft }: { draft: FileDraft }) {
  const left = useLeftOut(leftOut(draft.id));
  const { busy, apply, undo, dismiss, restore } = useFileDraft(draft);
  const beside = useUI((ui) => ui.reader?.ref === draft.ref); // It's open already.
  const pending = draft.status === "pending";
  const [open, setOpen] = useState(pending);
  const [status, setStatus] = useState(draft.status);
  if (status !== draft.status) {
    // Applied, the list folds away; taken back, it's there to look at again.
    setStatus(draft.status);
    setOpen(pending);
  }
  const [all, setAll] = useState(false);
  const list = useId();
  const kind = kindOf(draft.filename);
  const { Icon } = KINDS[kind];
  const changes = draft.changes;
  const kept = changes.filter((change) => !left.includes(change.id));
  const applied = changes.filter((change) => change.applied);
  // With some left out, the totals come out differently again.
  const part = pending && kept.length > 0 && kept.length < changes.length;
  const look = useFilePreview(
    draft,
    kept.map((change) => change.id),
    part && !!draft.effects?.length,
  );
  const effects = (part && look.data?.effects) || (draft.effects ?? []);
  if (draft.status === "dismissed")
    return (
      <p className="edit-note" data-state="dismissed">
        <span>Discarded the changes to {draft.filename}.</span>
        <button type="button" disabled={busy} onClick={() => void restore()}>
          Bring back
        </button>
      </p>
    );
  const shown = all ? changes : changes.slice(0, FIRST);
  const show = () =>
    void openFile(draft.ref, draft.filename, {
      id: draft.id,
      message: draft.message_id,
    });
  return (
    <section
      className="edit-card"
      data-state={draft.status}
      data-slot="edit-card"
      aria-label={`${pending ? "Review the" : "Applied"} changes to ${draft.filename}`}
    >
      <header className="edit-head">
        <span className="files-icon edit-icon" data-kind={kind} aria-hidden>
          <Icon />
          {!pending && <Done />}
        </span>
        <span className="edit-title">
          <b>
            <Breakable name={draft.filename} />
          </b>
          <small aria-live="polite">
            {pending
              ? `${changesCopy(changes.length)} to review`
              : applied.length === changes.length
                ? `${changesCopy(applied.length)} applied`
                : `${applied.length} of ${changesCopy(changes.length)} applied`}
          </small>
        </span>
        {pending ? (
          <Button
            variant="outline"
            size="sm"
            className="edit-look"
            aria-label={`See the changes in ${draft.filename}`}
            onClick={show}
          >
            See in file
          </Button>
        ) : (
          <button
            type="button"
            className="edit-fold"
            aria-expanded={open}
            aria-controls={list}
            aria-label={`${open ? "Hide" : "Show"} what changed in ${draft.filename}`}
            onClick={() => setOpen(!open)}
          >
            <ChevronDown aria-hidden />
          </button>
        )}
      </header>
      <Collapsible open={open}>
        <CollapsibleContent id={list} className="edit-body">
          <ul className="edit-list" aria-label="Drafted changes">
            {shown.map((change, index) => (
              <ChangeRow
                key={change.id}
                change={change}
                before={shown[index - 1]}
                kept={pending ? !left.includes(change.id) : !!change.applied}
                onKeep={
                  pending
                    ? (keep) => keepChange(draft.id, change.id, keep)
                    : undefined
                }
              />
            ))}
          </ul>
          {changes.length > FIRST && (
            <button
              type="button"
              className="edit-more"
              aria-expanded={all}
              onClick={() => setAll(!all)}
            >
              {all ? "Show fewer" : `Show all ${changesCopy(changes.length)}`}
            </button>
          )}
          {effects.length > 0 && kept.length > 0 && <Results cells={effects} />}
        </CollapsibleContent>
      </Collapsible>
      <footer className="edit-foot">
        {pending ? (
          <>
            {changes.length > 3 && (
              <button
                type="button"
                className="edit-all"
                onClick={() =>
                  leaveOut(
                    draft.id,
                    kept.length ? changes.map((change) => change.id) : [],
                  )
                }
              >
                {kept.length ? "Untick all" : "Tick all"}
              </button>
            )}
            <Button
              variant="ghost"
              disabled={busy}
              onClick={() => void dismiss()}
            >
              Discard
            </Button>
            <Button
              disabled={busy || !kept.length}
              onClick={() => void apply(kept.map((change) => change.id))}
            >
              {kept.length ? `Apply ${changesCopy(kept.length)}` : "Apply"}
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
                Undo
              </Button>
            )}
            <Button variant="outline" asChild>
              <a
                href={files.download(draft.ref)}
                download
                aria-label={`Download ${draft.filename}`}
              >
                <ArrowDownToLine aria-hidden />
                Download
              </a>
            </Button>
            {!beside && (
              <Button
                variant="outline"
                onClick={() => void openFile(draft.ref, draft.filename)}
              >
                Open
              </Button>
            )}
          </>
        )}
      </footer>
    </section>
  );
}

/** The tick on the file's icon once its changes are made. */
export function Done() {
  return (
    <svg className="edit-done" viewBox="0 0 16 16" aria-hidden>
      <circle cx="8" cy="8" r="7" />
      <path d="M4.8 8.3l2.2 2.2 4.2-4.6" pathLength={20} />
    </svg>
  );
}

/** A tick that draws itself; the real checkbox lies over it. */
export function Tick(props: React.ComponentProps<"input">) {
  return (
    <span className="tick">
      <input type="checkbox" {...props} />
      <svg viewBox="0 0 16 16" aria-hidden>
        <path d="M3.8 8.4l2.7 2.7 5.6-6.1" pathLength={20} />
      </svg>
    </span>
  );
}

/** One change: where it is (once for all that are there), a tick, and what goes and comes. */
function ChangeRow({
  change,
  before,
  kept,
  onKeep,
}: {
  change: FileChange;
  before?: FileChange;
  kept: boolean;
  /** Without it the row only says what was done. */
  onKeep?: (keep: boolean) => void;
}) {
  const id = useId();
  const where = about(change);
  const [first] = change.cells ?? [];
  const head = !!where && (!before || about(before) !== where || !!first);
  const table = rowsOf(change);
  return (
    <li
      className="edit-change"
      data-kept={kept || undefined}
      data-head={
        head || !before || !!first !== !!before.cells?.length || undefined
      }
    >
      {head && <p className="edit-where">{where}</p>}
      <div className="edit-row">
        {onKeep && (
          <Tick
            checked={kept}
            aria-label={spoken(change)}
            aria-describedby={id}
            onChange={(event) => onKeep(event.target.checked)}
          />
        )}
        <div className="edit-what" id={id}>
          {change.pieces?.length ? (
            <Words change={change} />
          ) : table ? (
            <Rows table={table} kind={change.kind} />
          ) : (
            <Cells cells={change.cells ?? []} />
          )}
          {!onKeep && !kept && <small className="edit-left">Left out</small>}
        </div>
      </div>
    </li>
  );
}

/** A line's words: what goes struck through, what comes on green. Whole paragraphs that come
 * or go stand as they will: a heading, a bullet. */
function Words({ change }: { change: FileChange }) {
  const [all, setAll] = useState(false);
  const pieces = change.pieces ?? [];
  const looks = change.looks ?? [];
  const [only] = pieces;
  const whole = pieces.length === 1 && only.kind !== "same";
  const long = whole && only.text.length > LONG;
  return (
    <>
      <div className="edit-words" data-cut={(long && !all) || undefined}>
        {whole ? (
          only.text.split("\n").map((text, index) => (
            <p key={index} data-look={looks[index] || undefined}>
              <Piece piece={{ ...only, text: text || " " }} />
            </p>
          ))
        ) : (
          <p>
            {clipped(pieces).map((piece, index) => (
              <Piece key={index} piece={piece} />
            ))}
          </p>
        )}
      </div>
      {long && (
        <button
          type="button"
          className="edit-more"
          aria-expanded={all}
          onClick={() => setAll(!all)}
        >
          {all ? "Show less" : "Show all of it"}
        </button>
      )}
    </>
  );
}

export function Piece({ piece }: { piece: FilePiece }) {
  if (piece.kind === "same") return <>{piece.text}</>;
  return piece.kind === "out" ? (
    <del>{piece.text}</del>
  ) : (
    <ins>{piece.text}</ins>
  );
}

/** Rows that come or go, under their columns' headings. */
function Rows({ table, kind }: { table: RowsTable; kind: FileChange["kind"] }) {
  const [all, setAll] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  const [wide, setWide] = useState(false);
  useLayoutEffect(() => {
    const element = box.current;
    if (!element) return;
    const measure = () =>
      setWide(element.scrollWidth > element.clientWidth + 1);
    const observer = new ResizeObserver(measure);
    observer.observe(element);
    measure();
    return () => observer.disconnect();
  }, []);
  const rows = all ? table.rows : table.rows.slice(0, ROWS);
  const text = (cell?: FileCell) =>
    (kind === "remove" ? cell?.before : cell?.after) ?? "";
  // A column of numbers has its heading over them, on the right.
  const right = table.heads.map((_, index) =>
    table.rows.every(
      (row) => !text(row.cells[index]) || numeric(text(row.cells[index])),
    ),
  );
  return (
    <>
      <div
        ref={box}
        className="edit-rows"
        data-wide={wide || undefined}
        {...(wide && { tabIndex: 0, role: "group", "aria-label": "Rows" })}
      >
        <table data-kind={kind}>
          {table.heads.some(Boolean) && (
            <thead>
              <tr>
                {table.heads.map((head, index) => (
                  <th
                    key={index}
                    scope="col"
                    data-right={right[index] || undefined}
                  >
                    {head}
                  </th>
                ))}
              </tr>
            </thead>
          )}
          <tbody>
            {rows.map((row, at) => (
              <tr key={row.name || at}>
                {row.cells.map((cell, index) => (
                  <td
                    key={index}
                    data-right={right[index] || undefined}
                    title={cell?.formula || undefined}
                  >
                    {text(cell)}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {table.rows.length > ROWS && (
        <button
          type="button"
          className="edit-more"
          aria-expanded={all}
          onClick={() => setAll(!all)}
        >
          {all ? "Show fewer" : `Show all ${table.rows.length} rows`}
        </button>
      )}
    </>
  );
}

/** Cells here and there: which one, what it said and what it will. */
function Cells({ cells }: { cells: FileCell[] }) {
  const [all, setAll] = useState(false);
  const shown = all ? cells : cells.slice(0, FIRST);
  return (
    <>
      <ul className="edit-cells">
        {shown.map((cell, index) => (
          <CellLine key={cell.cell + index} cell={cell} />
        ))}
      </ul>
      {cells.length > FIRST && (
        <button
          type="button"
          className="edit-more"
          aria-expanded={all}
          onClick={() => setAll(!all)}
        >
          {all ? "Show fewer" : `Show all ${cells.length} cells`}
        </button>
      )}
    </>
  );
}

function CellLine({
  cell,
  result = false,
}: {
  cell: FileCell;
  /** A result that follows: nothing is typed into it. */
  result?: boolean;
}) {
  return (
    <li>
      <span className="edit-cell">
        <span>{cell.label || cell.cell}</span>
        {cell.label && <small>{cell.cell}</small>}
      </span>
      <span className="edit-values">
        {result ? (
          <>
            <span>{cell.before || "empty"}</span>
            <ArrowRight aria-label="becomes" role="img" />
            <b>{cell.after || "empty"}</b>
          </>
        ) : (
          <>
            {cell.before && <del>{cell.before}</del>}
            {cell.after ? (
              <ins>{cell.after}</ins>
            ) : (
              cell.before && <i>cleared</i>
            )}
          </>
        )}
      </span>
      {!result && cell.formula && (
        <code className="edit-formula">{cell.formula}</code>
      )}
    </li>
  );
}

/** Totals and other results that come out differently, though nothing's typed into them. */
function Results({ cells }: { cells: FileCell[] }) {
  const [all, setAll] = useState(false);
  const shown = all ? cells : cells.slice(0, RESULTS);
  return (
    <div className="edit-results">
      <h4>Results that change</h4>
      <ul className="edit-cells">
        {shown.map((cell) => (
          <CellLine key={cell.cell} cell={cell} result />
        ))}
      </ul>
      {cells.length > RESULTS && (
        <button
          type="button"
          className="edit-more"
          aria-expanded={all}
          onClick={() => setAll(!all)}
        >
          {all ? "Show fewer" : `Show all ${cells.length}`}
        </button>
      )}
    </div>
  );
}
