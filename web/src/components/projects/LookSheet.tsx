import { useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "react-router";
import { toast } from "sonner";
import { FormSheet } from "@/components/app/FormSheet";
import { Button } from "@/components/ui/button";
import { refreshProjects } from "@/hooks/useProject";
import { api } from "@/lib/api";
import {
  COLORS,
  guessLook,
  projectPath,
  type Folder,
  type ProjectColor,
  type ProjectIcon as IconName,
} from "@/lib/projects";
import { useProjectSheet, type ProjectOpening } from "@/stores/projects";
import { ICONS, ProjectIcon } from "./ProjectIcon";

/** A new project, or an existing one's name, icon and colour. While you type the name of a
 * new one it picks an icon that goes with it, until you pick one yourself. */
export function LookSheet({
  opening,
  open,
  onClose,
}: {
  opening: Extract<ProjectOpening, { kind: "new" | "look" }>;
  open: boolean;
  onClose: () => void;
}) {
  const query = useQueryClient();
  const navigate = useNavigate();
  const project = opening.kind === "look" ? opening.project : undefined;
  const chat = opening.kind === "new" ? opening.chat : undefined;
  const [name, setName] = useState(project?.name ?? "");
  const [icon, setIcon] = useState<IconName | null>(project?.icon ?? null);
  const [color, setColor] = useState<ProjectColor | null>(
    project?.color ?? null,
  );
  // Made, but the chat couldn't be moved into it: trying again doesn't make another.
  const [made, setMade] = useState<Folder>();
  const [saving, setSaving] = useState(false);
  const [problem, setProblem] = useState("");
  const guess = project ? undefined : guessLook(name);
  const look = {
    icon: icon ?? guess?.icon ?? "folder",
    color: color ?? guess?.color ?? "gray",
  } as const;
  const save = async () => {
    if (!name.trim() || saving) return;
    setSaving(true);
    setProblem("");
    try {
      const body = { name: name.trim(), ...look };
      if (project) await api(`/folders/${project.id}`, body, "PATCH");
      else {
        const created = made ?? (await api<Folder>("/folders", body));
        setMade(created);
        if (chat) {
          await api(`/chats/${chat.id}`, { folder_id: created.id }, "PATCH");
          toast(`Moved to ${created.name}`, {
            action: {
              label: "Open",
              onClick: () => void navigate(projectPath(created.id)),
            },
          });
        } else void navigate(projectPath(created.id));
      }
      refreshProjects(query);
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
      title={project ? "Name and icon" : "New project"}
      description={
        project
          ? "How the project looks in the side menu."
          : chat
            ? `“${chat.title}” moves into it.`
            : "Chats that share instructions and files."
      }
      from={() => useProjectSheet.getState().from}
      onClose={onClose}
      onSubmit={() => void save()}
      foot={
        <Button type="submit" disabled={!name.trim() || saving}>
          {project ? "Save" : "Create project"}
        </Button>
      }
    >
      <div className="look-name">
        <ProjectIcon key={look.icon} look={look} tile />
        <input
          autoFocus={!project}
          aria-label="Project name"
          aria-invalid={problem ? true : undefined}
          aria-describedby={problem ? "project-problem" : undefined}
          placeholder="Project name"
          enterKeyHint="done"
          maxLength={80}
          value={name}
          onChange={(event) => setName(event.target.value)}
        />
      </div>
      {problem && (
        <p id="project-problem" role="alert" className="look-problem">
          {problem}
        </p>
      )}
      <fieldset className="look-colors">
        <legend className="sr-only">Color</legend>
        {COLORS.map(({ id, label }) => (
          <label key={id} data-color={id} title={label}>
            <input
              type="radio"
              name="project-color"
              aria-label={label}
              checked={look.color === id}
              onChange={() => setColor(id)}
            />
            <span aria-hidden />
          </label>
        ))}
      </fieldset>
      <fieldset className="look-icons" data-color={look.color}>
        <legend className="sr-only">Icon</legend>
        {ICONS.map(({ id, label, Icon }) => (
          <label key={id} title={label}>
            <input
              type="radio"
              name="project-icon"
              aria-label={label}
              checked={look.icon === id}
              onChange={() => setIcon(id)}
            />
            <Icon aria-hidden />
          </label>
        ))}
      </fieldset>
    </FormSheet>
  );
}
