import { useRef, type ReactNode } from "react";
import { useQuery } from "@tanstack/react-query";
import {
  BookOpen,
  ClipboardPaste,
  Download,
  Eye,
  FileX2,
  MoreHorizontal,
  Upload,
  X,
} from "lucide-react";
import { IconButton } from "@/components/app/IconButton";
import { KINDS, kindOf } from "@/components/files/kinds";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { forgetUpload, useProjectFiles } from "@/hooks/useProject";
import { api, type Bootstrap } from "@/lib/api";
import { fileRef, files, openFile, readable } from "@/lib/files";
import { fileFacts, type Project, type ProjectFile } from "@/lib/projects";
import { useProjectUploads } from "@/stores/projects";
import { useUI } from "@/stores/ui";

/** Choosing files for a project: a hidden field, and what opens it. */
export function useFilePicker(onFiles: (files: File[]) => void) {
  const field = useRef<HTMLInputElement>(null);
  const kinds = useQuery({
    queryKey: ["bootstrap"],
    queryFn: () => api<Bootstrap>("/bootstrap"),
    staleTime: Infinity,
  }).data?.attachment_extensions;
  return {
    choose: () => field.current?.click(),
    picker: (
      <input
        ref={field}
        type="file"
        multiple
        hidden
        aria-label="Upload files to the project"
        accept={[...(kinds?.document ?? []), ...(kinds?.text ?? [])].join(",")}
        onChange={(event) => {
          onFiles(Array.from(event.target.files ?? []));
          event.target.value = "";
        }}
      />
    ),
  };
}

/** Where a project's files come from. */
export const WAYS = [
  { id: "upload", label: "Upload files", Icon: Upload },
  { id: "text", label: "Write or paste text", Icon: ClipboardPaste },
  { id: "library", label: "From your Library", Icon: BookOpen },
] as const;

function FileRow({
  file,
  onOpen,
  remove,
}: {
  file: ProjectFile;
  onOpen?: () => void;
  remove: (file: ProjectFile) => void;
}) {
  const kind = kindOf(file.filename);
  const { Icon } = KINDS[kind];
  const ref = fileRef.library(file.id);
  const open = useUI((ui) => ui.reader?.ref === ref);
  const show =
    readable(file.filename) &&
    (() => {
      onOpen?.();
      void openFile(ref, file.filename);
    });
  const words = (
    <>
      <span className="files-name">{file.filename}</span>
      <span className="files-meta" data-status={file.status}>
        {fileFacts(file)}
      </span>
    </>
  );
  return (
    <li className="files-row" data-kind={kind} data-open={open || undefined}>
      <span className="files-icon" aria-hidden>
        <Icon />
      </span>
      {show ? (
        <button
          type="button"
          className="files-open"
          aria-label={`Open ${file.filename}`}
          onClick={show}
        >
          {words}
        </button>
      ) : (
        <span className="files-open">{words}</span>
      )}
      <DropdownMenu modal={false}>
        <DropdownMenuTrigger asChild>
          <IconButton label={`More for ${file.filename}`}>
            <MoreHorizontal />
          </IconButton>
        </DropdownMenuTrigger>
        <DropdownMenuContent align="end">
          {show && (
            <DropdownMenuItem onSelect={show}>
              <Eye />
              Open
            </DropdownMenuItem>
          )}
          <DropdownMenuItem asChild>
            <a href={files.download(ref)} download={file.filename}>
              <Download />
              Download
            </a>
          </DropdownMenuItem>
          <DropdownMenuSeparator />
          <DropdownMenuItem variant="destructive" onSelect={() => remove(file)}>
            <FileX2 />
            Remove from project
          </DropdownMenuItem>
        </DropdownMenuContent>
      </DropdownMenu>
    </li>
  );
}

/** A project's files, and the ones on their way in. Each says how the chats have it: in full
 * with every message, or looked up when a question needs it. */
export function ProjectFiles({
  project,
  empty,
  onOpen,
}: {
  project: Project;
  empty: ReactNode;
  /** Runs before a file opens beside the page (a sheet closes). */
  onOpen?: () => void;
}) {
  const actions = useProjectFiles(project.id);
  const uploads = useProjectUploads((state) => state.uploads).filter(
    (upload) => upload.project === project.id,
  );
  const known = project.documents ?? [];
  if (!known.length && !uploads.length) return empty;
  const looked = known.some((file) => file.status === "ready" && !file.along);
  return (
    <>
      <ul className="files-list project-files" aria-label="Project files">
        {known.map((file) => (
          <FileRow
            key={file.id}
            file={file}
            onOpen={onOpen}
            remove={(file) => void actions.remove(file)}
          />
        ))}
        {uploads.map((upload) => {
          const kind = kindOf(upload.name);
          const { Icon } = KINDS[kind];
          return (
            <li key={upload.key} className="files-row" data-kind={kind}>
              <span className="files-icon" aria-hidden>
                <Icon />
              </span>
              <span className="files-open">
                <span className="files-name">{upload.name}</span>
                <span
                  className="files-meta"
                  role={upload.problem ? "alert" : "status"}
                  data-status={upload.problem ? "failed" : undefined}
                >
                  {upload.problem ??
                    (upload.percent < 100
                      ? `Uploading, ${upload.percent}%`
                      : "Uploading, nearly there")}
                </span>
              </span>
              {upload.problem ? (
                <IconButton
                  label={`Dismiss ${upload.name}`}
                  onClick={() => forgetUpload(upload.key)}
                >
                  <X />
                </IconButton>
              ) : (
                <span
                  className="files-progress"
                  style={{ transform: `scaleX(${upload.percent / 100})` }}
                  aria-hidden
                />
              )}
            </li>
          );
        })}
      </ul>
      {looked && !project.looked_up && (
        <p className="project-note">
          Long files are searched word by word.{" "}
          <button
            type="button"
            onClick={() => {
              onOpen?.();
              useUI.getState().set({ settings: true, settingsPane: "Library" });
            }}
          >
            Choose an embedding model
          </button>{" "}
          to search them by meaning too.
        </p>
      )}
    </>
  );
}
