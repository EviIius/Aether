import { useEffect, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Check, Search } from "lucide-react";
import { FormSheet } from "@/components/app/FormSheet";
import { KINDS, kindOf } from "@/components/files/kinds";
import { Button } from "@/components/ui/button";
import { Loading } from "@/components/ui/loading";
import { Textarea } from "@/components/ui/textarea";
import { useProject, useProjectFiles } from "@/hooks/useProject";
import { api } from "@/lib/api";
import type { components } from "@/lib/api-types";
import { lately, type Project } from "@/lib/projects";
import {
  keepWords,
  unsavedWords,
  useProjectSheet,
  type FilesView,
} from "@/stores/projects";
import { ProjectFiles, WAYS, useFilePicker } from "./ProjectFiles";

const WORDS: Record<FilesView, { title: string; description: string }> = {
  list: {
    title: "Files",
    description:
      "Every chat of the project has them. Short ones go along with each message, long ones are looked up when needed.",
  },
  text: {
    title: "Write or paste text",
    description: "It becomes one of the project’s files.",
  },
  library: {
    title: "From your Library",
    description: "They stay in the Library, and the project has them too.",
  },
};

/** A project's files in a sheet of up to three pages: the list, words typed or pasted in, and
 * the Library's files. */
export function FilesSheet({
  id,
  first = "list",
  open,
  onClose,
}: {
  id: string;
  first?: FilesView;
  open: boolean;
  onClose: () => void;
}) {
  const project = useProject(id).data;
  const actions = useProjectFiles(id);
  const [{ view, enter }, setPage] = useState<{
    view: FilesView;
    enter?: "on" | "back";
  }>({ view: first });
  const setView = (view: FilesView) =>
    setPage({ view, enter: view === first ? "back" : "on" });
  const [title, setTitle] = useState(unsavedWords(`title/${id}`) ?? "");
  const [text, setText] = useState(unsavedWords(`text/${id}`) ?? "");
  const write = (title: string, text: string) => {
    setTitle(title);
    setText(text);
    keepWords(`title/${id}`, title || undefined);
    keepWords(`text/${id}`, text || undefined);
  };
  const [chosen, setChosen] = useState<string[]>([]);
  const [saving, setSaving] = useState(false);
  const ready = view === "text" ? !!text.trim() : chosen.length > 0;
  const save = async () => {
    if (view === "list" || !ready || saving) return;
    setSaving(true);
    const added = await (view === "text"
      ? actions.text(title.trim(), text)
      : actions.add(chosen));
    setSaving(false);
    if (!added) return;
    if (view === "text") write("", "");
    if (first !== "list") {
      onClose();
      return;
    }
    setChosen([]);
    setView("list");
  };
  return (
    <FormSheet
      {...WORDS[view]}
      open={open}
      tall
      from={() => useProjectSheet.getState().from}
      onBack={view === first ? undefined : () => setView(first)}
      onClose={onClose}
      onSubmit={() => void save()}
      foot={
        view !== "list" && (
          <Button type="submit" disabled={!ready || saving}>
            {view === "library" && chosen.length > 1
              ? `Add ${chosen.length} files`
              : "Add to project"}
          </Button>
        )
      }
    >
      <div key={view} className="form-page" data-enter={enter}>
        {view === "list" ? (
          <List id={id} project={project} onView={setView} onClose={onClose} />
        ) : view === "text" ? (
          <div className="form-ask project-text">
            <input
              aria-label="Title"
              placeholder="Title (optional)"
              maxLength={120}
              value={title}
              onChange={(event) => write(event.target.value, text)}
            />
            <Textarea
              autoFocus
              aria-label="Text"
              placeholder="Notes, a list of names, an email…"
              rows={9}
              maxLength={400_000}
              value={text}
              onChange={(event) => write(title, event.target.value)}
            />
          </div>
        ) : (
          <Library project={project} chosen={chosen} onChoose={setChosen} />
        )}
      </div>
    </FormSheet>
  );
}

function List({
  id,
  project,
  onView,
  onClose,
}: {
  id: string;
  project?: Project;
  onView: (view: FilesView) => void;
  onClose: () => void;
}) {
  const actions = useProjectFiles(id);
  const { choose, picker } = useFilePicker(actions.upload);
  return (
    <>
      <div className="inset-group">
        {WAYS.map(({ id, label, Icon }) => (
          <button
            key={id}
            type="button"
            className="drawer-row"
            onClick={() => (id === "upload" ? choose() : onView(id))}
          >
            <Icon aria-hidden />
            <span className="drawer-row-text">{label}</span>
          </button>
        ))}
      </div>
      {picker}
      {project ? (
        <ProjectFiles
          project={project}
          onOpen={onClose}
          empty={
            <p className="project-note">
              A style guide, a price list, notes: what you’d otherwise attach
              again and again. PDF, Word, Excel, PowerPoint and text files, up
              to 100 MB each.
            </p>
          }
        />
      ) : (
        <Loading label="Loading the files…" height="h-14" />
      )}
    </>
  );
}

/** Files that are in the Library already, to tick. */
function Library({
  project,
  chosen,
  onChoose,
}: {
  project?: Project;
  chosen: string[];
  onChoose: (documents: string[]) => void;
}) {
  const library = useQuery({
    queryKey: ["library", "project"],
    queryFn: () => api<components["schemas"]["LibraryIndex"]>("/library"),
  });
  const [filter, setFilter] = useState("");
  const field = useRef<HTMLInputElement>(null);
  const known = new Set(project?.documents?.map((file) => file.id));
  const documents = [...(library.data?.documents ?? [])].sort((a, b) =>
    b.updated_at.localeCompare(a.updated_at),
  );
  const words = filter.trim().toLowerCase();
  const shown = documents.filter((one) =>
    one.filename.toLowerCase().includes(words),
  );
  const many = documents.length > 7;
  useEffect(() => {
    if (many && matchMedia("(hover: hover)").matches)
      field.current?.focus({ preventScroll: true });
  }, [many]);
  if (library.isError)
    return (
      <p role="alert" className="look-problem">
        Couldn’t open the Library.{" "}
        <button type="button" onClick={() => void library.refetch()}>
          Try again
        </button>
      </p>
    );
  if (!library.data)
    return <Loading label="Loading your Library…" height="h-14" />;
  if (!documents.length)
    return (
      <p className="project-note">
        Your Library is empty. Files you add in Settings › Library, and answers
        you save, show up here.
      </p>
    );
  return (
    <>
      {many && (
        <label className="project-find">
          <Search aria-hidden />
          <input
            ref={field}
            aria-label="Find a file"
            placeholder="Find a file"
            enterKeyHint="search"
            value={filter}
            onChange={(event) => setFilter(event.target.value)}
            onKeyDown={(event) => {
              // It finds, it doesn't add.
              if (event.key === "Enter" && !event.metaKey && !event.ctrlKey)
                event.preventDefault();
            }}
          />
        </label>
      )}
      <ul className="files-list" aria-label="Library files">
        {shown.map((one) => {
          const kind = kindOf(one.filename);
          const { Icon } = KINDS[kind];
          const there = known.has(one.id);
          const picked = there || chosen.includes(one.id);
          return (
            <li key={one.id} className="files-row" data-kind={kind}>
              <label className="project-pick">
                <span className="files-icon" aria-hidden>
                  <Icon />
                </span>
                <span className="files-open">
                  <span className="files-name">{one.filename}</span>
                  <span className="files-meta">
                    {there ? "In the project" : lately(one.updated_at)}
                  </span>
                </span>
                <input
                  type="checkbox"
                  checked={picked}
                  disabled={there}
                  onChange={() =>
                    onChoose(
                      picked
                        ? chosen.filter((id) => id !== one.id)
                        : [...chosen, one.id],
                    )
                  }
                />
                <span className="project-tick" aria-hidden>
                  <Check />
                </span>
              </label>
            </li>
          );
        })}
      </ul>
      {!shown.length && (
        <p className="project-note" role="status">
          No file matches “{filter.trim()}”.
        </p>
      )}
    </>
  );
}
