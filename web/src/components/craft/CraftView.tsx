import type { CSSProperties, ReactNode } from "react";
import {
  ChevronLeft,
  Download,
  History,
  Info,
  MessageSquareText,
  X,
} from "lucide-react";
import { IconButton } from "@/components/app/IconButton";
import { KINDS, kindOf } from "@/components/files/kinds";
import { Button } from "@/components/ui/button";
import type { Now } from "./session";

/** "1 chart", "1 chart and 2 pictures", "1 chart, 2 pictures and 9 words" */
export const listed = (things: string[]) =>
  things.length < 2
    ? things.join("")
    : `${things.slice(0, -1).join(", ")} and ${things.at(-1)}`;

/** How it is with the file, in the bar. */
export function said(now: Now, app: { name: string; itself: boolean }) {
  const into = now.copy === "made" ? ` to ${now.file.name}` : "";
  if (now.stage === "failed") return app.name;
  if (now.stage !== "open") return `Opening in ${app.name}…`;
  // One that saves when he says so has its changes waiting until then.
  if (now.saving === "changed" && !app.itself) return "Unsaved changes";
  if (now.saving === "saving" || now.saving === "changed")
    return `Saving${into}…`;
  if (now.saving === "saved") return `Saved${into}`;
  if (now.saving === "failed") return now.problem ?? "Not saved yet";
  return app.name;
}

/** What the file has that the editor can't keep, and where his changes go for it. */
function Note({
  now,
  app,
  owned,
  onOver,
  onClose,
}: {
  now: Now;
  app: { name: string };
  /** It's one of his files, and not one of a chat or the Library, which have their original. */
  owned: boolean;
  onOver: () => void;
  onClose: () => void;
}) {
  const where = {
    wanted: "Your changes go into a copy, and the file stays as it is.",
    made: `Your changes are in ${now.file.name}, and the file is as it was.`,
    "": owned
      ? "What it was stays under Earlier versions."
      : "The original stays as it is.",
  }[now.copy];
  return (
    <div className="craft-note" role="status">
      <Info aria-hidden />
      <p>
        {app.name} can't keep {listed(now.lost)} of this file. {where}
      </p>
      {now.copy === "wanted" && (
        <Button size="sm" variant="ghost" onClick={onOver}>
          <History aria-hidden /> Change the file itself
        </Button>
      )}
      <IconButton label="Close this note" onClick={onClose}>
        <X />
      </IconButton>
    </div>
  );
}

/** Until the editor is there, and when it can't be. */
function Waiting({
  now,
  app,
  onAgain,
  onLeave,
}: {
  now: Now;
  app: { name: string };
  onAgain: () => void;
  onLeave: () => void;
}) {
  const kind = kindOf(now.file.name);
  const { Icon } = KINDS[kind];
  if (now.stage === "failed")
    return (
      <div className="craft-wait" role="alert">
        <b>{app.name} couldn't open this file</b>
        <p>{now.problem || "It gave no reason."}</p>
        <span>
          <Button size="sm" onClick={onAgain}>
            Try again
          </Button>
          <Button size="sm" variant="ghost" onClick={onLeave}>
            Close
          </Button>
        </span>
      </div>
    );
  const open = now.stage === "open";
  const fetched = now.stage === "getting" && now.share > 0 && now.share < 1;
  return (
    <div
      className="craft-wait"
      data-state={open ? "done" : "on"}
      aria-hidden={open || undefined}
    >
      <span className="craft-sheet" data-kind={kind}>
        <Icon aria-hidden />
      </span>
      <p>{fetched ? `Getting ${app.name} ready` : `Opening ${app.name}`}</p>
      <span
        className="craft-share"
        role="progressbar"
        aria-label={`Opening ${app.name}`}
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={Math.round(now.share * 100)}
        data-stage={now.stage}
        style={{ "--share": now.share } as CSSProperties}
      />
    </div>
  );
}

/** What's around an editor: the bar on top, a note under it, and what's there until it's open. */
export function CraftView({
  now,
  app,
  owned,
  title,
  box,
  noted,
  leaving,
  children,
  onDone,
  onAsk,
  onDownload,
  onOver,
  onNoted,
  onAgain,
  onLeave,
}: {
  now: Now;
  app: { name: string; itself: boolean };
  owned: boolean;
  title: ReactNode;
  /** The font box, for one that has words. */
  box?: ReactNode;
  /** He has read the note, and closed it. */
  noted: boolean;
  /** It's being closed: what was done last is saved first. */
  leaving: boolean;
  /** The editor in its frame. */
  children?: ReactNode;
  onDone: () => void;
  onAsk: () => void;
  onDownload: () => void;
  onOver: () => void;
  onNoted: () => void;
  onAgain: () => void;
  onLeave: () => void;
}) {
  const { Icon } = KINDS[kindOf(now.file.name)];
  const still = now.stage !== "open" || leaving;
  return (
    <>
      <header className="craft-bar">
        <Button
          size="sm"
          variant="ghost"
          className="craft-done"
          disabled={leaving}
          onClick={onDone}
        >
          <ChevronLeft aria-hidden />
          {leaving && now.saving === "changed" ? "Saving…" : "Done"}
        </Button>
        <div className="craft-name">
          <Icon aria-hidden />
          {title}
          <span
            className="craft-status"
            data-state={now.saving || undefined}
            aria-live={now.saving === "failed" ? "polite" : "off"}
          >
            {said(now, app)}
          </span>
        </div>
        <div className="craft-acts">
          {box}
          <Button size="sm" variant="ghost" disabled={still} onClick={onAsk}>
            <MessageSquareText aria-hidden /> Ask
          </Button>
          <Button
            size="sm"
            variant="ghost"
            disabled={still}
            onClick={onDownload}
          >
            <Download aria-hidden /> Download
          </Button>
        </div>
      </header>
      {now.lost.length > 0 && !noted && (
        <Note {...{ now, app, owned, onOver, onClose: onNoted }} />
      )}
      <div className="craft-stage" data-stage={now.stage}>
        {children}
        <Waiting {...{ now, app, onAgain, onLeave }} />
      </div>
    </>
  );
}
