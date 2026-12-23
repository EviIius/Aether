import { useEffect, useRef, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { FormSheet } from "@/components/app/FormSheet";
import { Button } from "@/components/ui/button";
import { Loading } from "@/components/ui/loading";
import { Textarea } from "@/components/ui/textarea";
import { useMediaQuery } from "@/hooks/useMediaQuery";
import { useProject } from "@/hooks/useProject";
import { api } from "@/lib/api";
import type { Folder, Project } from "@/lib/projects";
import { keepWords, unsavedWords, useProjectSheet } from "@/stores/projects";

const MOST = 8000;

/** What Aether is told before every message of a project's chats. */
export function InstructionsSheet({
  id,
  open,
  onClose,
}: {
  id: string;
  open: boolean;
  onClose: () => void;
}) {
  const query = useQueryClient();
  const project = useProject(id);
  const saved = project.data?.instructions;
  const draft = `instructions/${id}`;
  const [text, setText] = useState(unsavedWords(draft) ?? saved);
  const [restored] = useState(unsavedWords(draft) !== undefined);
  const write = (text: string) => {
    setText(text);
    keepWords(draft, text.trim() === saved ? undefined : text);
  };
  const [saving, setSaving] = useState(false);
  const [problem, setProblem] = useState("");
  const field = useRef<HTMLTextAreaElement>(null);
  // Opened from a menu, the project may still be on its way.
  useEffect(() => {
    if (saved !== undefined) setText((text) => text ?? saved);
  }, [saved]);
  const ready = text !== undefined;
  const phone = useMediaQuery("(max-width: 639px)");
  useEffect(() => {
    const el = field.current;
    // On a phone the keyboard would cover what's there to read.
    if (!ready || !el || (phone && el.value)) return;
    el.focus({ preventScroll: true });
    el.setSelectionRange(el.value.length, el.value.length);
  }, [ready, phone]);
  const save = async () => {
    if (text === undefined || saving) return;
    if (text.trim() === saved) {
      keepWords(draft);
      return onClose();
    }
    setSaving(true);
    setProblem("");
    try {
      const folder = await api<Folder>(
        `/folders/${id}`,
        { instructions: text.trim() },
        "PATCH",
      );
      query.setQueryData<Project>(
        ["project", id],
        (old) => old && { ...old, ...folder },
      );
      void query.invalidateQueries({ queryKey: ["folders"] });
      void query.invalidateQueries({ queryKey: ["project", id] });
      keepWords(draft);
      onClose();
    } catch (error) {
      setProblem(
        error instanceof Error ? error.message : "That didn't work. Try again.",
      );
    } finally {
      setSaving(false);
    }
  };
  return (
    <FormSheet
      open={open}
      title="Instructions"
      description={
        project.data
          ? `Aether follows these in every chat of ${project.data.name}.`
          : "Aether follows these in every chat of the project."
      }
      from={() => useProjectSheet.getState().from}
      onClose={onClose}
      onSubmit={() => void save()}
      foot={
        <Button type="submit" disabled={!ready || saving}>
          Save
        </Button>
      }
    >
      {ready ? (
        <div className="form-ask project-instructions">
          <Textarea
            ref={field}
            aria-label="Project instructions"
            placeholder={
              "What should Aether know, and how should it answer?\n\nTry “We're nine volunteers with 24 beds. Keep answers short, and give amounts in cups and gallons.”"
            }
            rows={8}
            maxLength={MOST}
            value={text}
            onChange={(event) => write(event.target.value)}
          />
        </div>
      ) : project.isError ? (
        <p role="alert" className="look-problem">
          Couldn’t open the instructions.{" "}
          <button type="button" onClick={() => void project.refetch()}>
            Try again
          </button>
        </p>
      ) : (
        <Loading label="Loading the instructions…" />
      )}
      {restored && saved !== undefined && text?.trim() !== saved && (
        <p className="project-note" role="status">
          Not saved yet.{" "}
          <button type="button" onClick={() => write(saved)}>
            {saved ? "Go back to the saved ones" : "Clear"}
          </button>
        </p>
      )}
      {(text?.length ?? 0) > MOST * 0.9 && (
        <p className="project-note" role="status">
          {(MOST - text!.length).toLocaleString()} characters left
        </p>
      )}
      {problem && (
        <p role="alert" className="look-problem">
          {problem}
        </p>
      )}
    </FormSheet>
  );
}
