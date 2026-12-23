import type { ReactNode } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { Ellipsis, FileText, Palette, ScrollText, Trash2 } from "lucide-react";
import { IconButton } from "@/components/app/IconButton";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { deleteProject } from "@/hooks/useProject";
import type { Folder } from "@/lib/projects";
import { openProject } from "@/stores/projects";

/** What can be done with a project, from its row in the side menu and from its page. */
export function ProjectMenu({
  project,
  first,
  onBefore,
  onDeleted,
}: {
  project: Folder;
  /** Items above the project's own. */
  first?: ReactNode;
  /** Runs before a sheet opens over this (the slide-over closes). */
  onBefore?: () => void;
  onDeleted?: () => void;
}) {
  const query = useQueryClient();
  const then = (action: () => void) => () => {
    onBefore?.();
    action();
  };
  return (
    <DropdownMenu modal={false}>
      <DropdownMenuTrigger asChild>
        <IconButton label={`Actions for project ${project.name}`}>
          <Ellipsis />
        </IconButton>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end">
        {first}
        <DropdownMenuItem
          onSelect={then(() => openProject({ kind: "look", project }))}
        >
          <Palette />
          Name and icon…
        </DropdownMenuItem>
        <DropdownMenuItem
          onSelect={then(() =>
            openProject({ kind: "instructions", id: project.id }),
          )}
        >
          <ScrollText />
          Instructions…
        </DropdownMenuItem>
        <DropdownMenuItem
          onSelect={then(() => openProject({ kind: "files", id: project.id }))}
        >
          <FileText />
          Files…
        </DropdownMenuItem>
        <DropdownMenuSeparator />
        <DropdownMenuItem
          variant="destructive"
          onSelect={then(
            () =>
              void deleteProject(query, project).then(
                (gone) => gone && onDeleted?.(),
              ),
          )}
        >
          <Trash2 />
          Delete project
        </DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}
