import { useMemo } from "react";
import {
  useQuery,
  useQueryClient,
  type QueryClient,
} from "@tanstack/react-query";
import { toast } from "sonner";
import { api, ApiError } from "@/lib/api";
import { ask } from "@/lib/ask";
import { uploadWithProgress } from "@/lib/attachments";
import { failureCopy, failureDetail } from "@/lib/errors";
import {
  goodbye,
  type Folder,
  type Project,
  type ProjectFile,
} from "@/lib/projects";
import { useProjectUploads, type ProjectUpload } from "@/stores/projects";

/** A project with its files. Asked for again while one of them is being read. */
export function useProject(id?: string) {
  return useQuery({
    queryKey: ["project", id],
    queryFn: () => api<Project>(`/folders/${id}`),
    enabled: !!id,
    // A project that's gone won't come back.
    retry: (count, error) =>
      count < 1 && !(error instanceof ApiError && error.code === "not_found"),
    refetchInterval: (query) =>
      query.state.data?.documents?.some((file) => file.status === "reading")
        ? 900
        : false,
  });
}

/** What changes with a project: the lists of projects and chats, and the open chat. */
export function refreshProjects(query: QueryClient) {
  for (const key of ["folders", "project", "folder-chats", "chats", "chat"])
    void query.invalidateQueries({ queryKey: [key] });
}

const say = (error: unknown) =>
  toast.error(failureCopy(error), { description: failureDetail(error) });

const change = (key: string, patch: Partial<ProjectUpload>) =>
  useProjectUploads.setState((state) => ({
    uploads: state.uploads.map((upload) =>
      upload.key === key ? { ...upload, ...patch } : upload,
    ),
  }));
export const forgetUpload = (key: string) =>
  useProjectUploads.setState((state) => ({
    uploads: state.uploads.filter((upload) => upload.key !== key),
  }));
// One at a time, in the order they were chosen.
let line = Promise.resolve();

/** Everything that's done to a project's files, from its page and its sheet. */
export function useProjectFiles(id: string) {
  const query = useQueryClient();
  return useMemo(() => {
    const took = (project: Project) => {
      query.setQueryData(["project", id], project);
      void query.invalidateQueries({ queryKey: ["folders"] });
      void query.invalidateQueries({ queryKey: ["library"] });
    };
    return {
      upload(files: File[]) {
        for (const file of files) {
          const key = crypto.randomUUID();
          useProjectUploads.setState((state) => ({
            uploads: [
              ...state.uploads,
              { key, project: id, name: file.name, percent: 0 },
            ],
          }));
          line = line.then(async () => {
            try {
              const before = query.getQueryData<Project>(["project", id]);
              const project = await uploadWithProgress<Project>(
                file,
                (percent) => change(key, { percent }),
                new AbortController().signal,
                `/api/folders/${id}/files`,
              );
              took(project);
              forgetUpload(key);
              if (before?.documents?.length === project.documents?.length)
                toast(`“${file.name}” was in the project already`);
            } catch (error) {
              change(key, {
                problem:
                  error instanceof Error ? error.message : "It didn't finish",
              });
            }
          });
        }
      },
      async text(title: string, text: string) {
        try {
          took(
            await api<Project>(`/folders/${id}/files/text`, { title, text }),
          );
          return true;
        } catch (error) {
          say(error);
          return false;
        }
      },
      async add(documents: string[]) {
        try {
          took(
            await api<Project>(`/folders/${id}/files/add`, {
              document_ids: documents,
            }),
          );
          return true;
        } catch (error) {
          say(error);
          return false;
        }
      },
      async remove(file: ProjectFile) {
        if (
          !file.shared &&
          !(await ask({
            title: `Remove “${file.filename}”?`,
            text: "Unless another project has it too, it's deleted.",
            confirm: "Remove",
            danger: true,
          }))
        )
          return;
        try {
          took(
            await api<Project>(
              `/folders/${id}/files/${file.id}`,
              undefined,
              "DELETE",
            ),
          );
          if (file.shared)
            toast("Removed from the project", {
              description: "It's still in your Library.",
            });
        } catch (error) {
          say(error);
        }
      },
    };
  }, [id, query]);
}

/** Ask, then delete a project. True once it's gone. */
export async function deleteProject(query: QueryClient, project: Folder) {
  if (
    !(await ask({
      title: `Delete “${project.name}”?`,
      text: goodbye(project),
      confirm: "Delete project",
      danger: true,
    }))
  )
    return false;
  try {
    await api(`/folders/${project.id}`, undefined, "DELETE");
  } catch (error) {
    say(error);
    return false;
  }
  query.removeQueries({ queryKey: ["project", project.id] });
  refreshProjects(query);
  void query.invalidateQueries({ queryKey: ["library"] });
  return true;
}
