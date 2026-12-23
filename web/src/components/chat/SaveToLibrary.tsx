import { useContext, useState } from "react";
import {
  useQuery,
  useQueryClient,
  type QueryClient,
} from "@tanstack/react-query";
import { BookOpen } from "lucide-react";
import { toast } from "sonner";
import { IconButton } from "@/components/app/IconButton";
import { ProjectIcon } from "@/components/projects/ProjectIcon";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { api, ApiError } from "@/lib/api";
import type { components } from "@/lib/api-types";
import { ChatProject, type Folder } from "@/lib/projects";

type Index = components["schemas"]["LibraryIndex"];
type Saved = components["schemas"]["LibraryDocument"];
export type SaveRequest = components["schemas"]["LibrarySave"];

/** Save an answer (or one of its web sources) into the Library, saying what happened. */
export async function saveToLibrary(
  body: SaveRequest,
  where = "your Library",
): Promise<boolean> {
  try {
    await api<Saved>("/library/save", body);
    toast.success(`Saved to ${where}`, {
      description: "Aether can search it from any chat.",
    });
    return true;
  } catch (error) {
    if (error instanceof ApiError && error.code === "document_duplicate")
      toast("Already in your Library");
    else
      toast.error("Couldn't save to the Library", {
        description: error instanceof Error ? error.message : undefined,
      });
    return false;
  }
}

/** Save an answer (or one of its web sources) as a file of the chat's project. */
export async function saveToProject(
  query: QueryClient,
  body: Pick<SaveRequest, "message_id" | "source">,
  project: Folder,
) {
  try {
    await api<Saved>("/library/save", { ...body, folder_id: project.id });
    toast.success(`Saved to ${project.name}`, {
      description: "Every chat of the project has it.",
    });
    for (const key of ["project", "folders", "library"])
      void query.invalidateQueries({ queryKey: [key] });
  } catch (error) {
    toast.error(`Couldn’t save to ${project.name}`, {
      description: error instanceof Error ? error.message : undefined,
    });
  }
}

/** The answer's "Save to Library" menu: Unfiled, or one of the collections. */
export function SaveToLibrary({
  messageId,
  source,
  label = "Save to Library",
}: {
  messageId: string;
  source?: number;
  label?: string;
}) {
  const [open, setOpen] = useState(false);
  const query = useQueryClient();
  const project = useContext(ChatProject);
  const index = useQuery({
    queryKey: ["library", "save"],
    queryFn: () => api<Index>("/library"),
    enabled: open,
    staleTime: 30_000,
  });
  const save = async (collection: { id: string; name: string } | null) => {
    const saved = await saveToLibrary(
      {
        message_id: messageId,
        source: source ?? null,
        collection_id: collection?.id ?? null,
      },
      collection ? collection.name : "your Library",
    );
    if (saved) void query.invalidateQueries({ queryKey: ["library"] });
  };
  const unavailable = index.data && !index.data.available;
  return (
    <DropdownMenu open={open} onOpenChange={setOpen}>
      <DropdownMenuTrigger asChild>
        <IconButton label={label}>
          <BookOpen />
        </IconButton>
      </DropdownMenuTrigger>
      <DropdownMenuContent>
        <DropdownMenuLabel>{label}</DropdownMenuLabel>
        {unavailable ? (
          <DropdownMenuItem disabled>
            The Library isn't available
          </DropdownMenuItem>
        ) : (
          <>
            {project && (
              <DropdownMenuItem
                onSelect={() =>
                  void saveToProject(
                    query,
                    { message_id: messageId, source: source ?? null },
                    project,
                  )
                }
              >
                <ProjectIcon look={project} />
                {project.name}
              </DropdownMenuItem>
            )}
            <DropdownMenuItem onSelect={() => void save(null)}>
              Unfiled
            </DropdownMenuItem>
            {(index.data?.collections ?? []).map((collection) => (
              <DropdownMenuItem
                key={collection.id}
                onSelect={() => void save(collection)}
              >
                {collection.name}
              </DropdownMenuItem>
            ))}
          </>
        )}
      </DropdownMenuContent>
    </DropdownMenu>
  );
}
