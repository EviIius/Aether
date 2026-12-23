import type { Dispatch, ReactNode, SetStateAction } from "react";
import {
  CalendarClock,
  Eye,
  Ellipsis,
  FileBraces,
  FileDown,
  FolderInput,
  FolderMinus,
  PenLine,
  Pin,
  PinOff,
  Plus,
  Trash2,
} from "lucide-react";
import { useNavigate } from "react-router";
import { toast } from "sonner";
import type { Chat } from "@/lib/api";
import { projectPath, type Folder } from "@/lib/projects";
import type { Routine } from "@/lib/routines";
import { openProject } from "@/stores/projects";
import { useUI } from "@/stores/ui";
import { ProjectIcon } from "@/components/projects/ProjectIcon";
import { IconButton } from "./IconButton";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuSub,
  DropdownMenuSubTrigger,
  DropdownMenuSubContent,
  DropdownMenuPortal,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
export type ChatAction = {
  chat: Chat;
  kind: "rename" | "delete" | "export-md" | "export-json";
};
export function ChatMenu({
  projects,
  chat,
  ui,
  mutate,
  setAction,
  routine,
  onRoutine,
  first,
  marked = false,
}: {
  /** Where it can move to. Without them, moving isn't offered. */
  projects?: Folder[];
  chat: Chat;
  ui: ReturnType<typeof useUI.getState>;
  mutate: (url: string, body: unknown, method?: string) => Promise<boolean>;
  setAction: Dispatch<SetStateAction<ChatAction | null>>;
  /** Whether this chat runs on a schedule, and how to set or change one. */
  /** What kind of task it has, if any. */
  routine?: Routine["kind"];
  onRoutine?: () => void;
  /** Items to put above the chat's own. */
  first?: ReactNode;
  /** A dot on the button: something in the menu needs a look. */
  marked?: boolean;
}) {
  const navigate = useNavigate();
  const move = async (to: Folder | null) => {
    const from = chat.folder_id;
    const put = (folder_id: string | null | undefined) =>
      mutate("/chats/" + chat.id, { folder_id: folder_id ?? null }, "PATCH");
    if (!(await put(to?.id))) return;
    toast(to ? `Moved to ${to.name}` : "Back in your history", {
      action: to
        ? {
            label: "Open",
            onClick: () => void navigate(projectPath(to.id)),
          }
        : { label: "Undo", onClick: () => void put(from) },
    });
  };
  return (
    <DropdownMenu modal={false}>
      <DropdownMenuTrigger asChild>
        <IconButton label={`Actions for ${chat.title}`} className="relative">
          <Ellipsis />
          {marked && (
            <span
              aria-hidden="true"
              className="absolute right-1 top-1 size-1.5 rounded-full bg-brand"
            />
          )}
        </IconButton>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end">
        {first}
        <DropdownMenuItem
          onSelect={() => {
            ui.set({ sidebar: false });
            setAction({ chat, kind: "rename" });
          }}
        >
          <PenLine />
          Rename
        </DropdownMenuItem>
        <DropdownMenuItem
          onSelect={async () => {
            if (
              await mutate(
                "/chats/" + chat.id,
                { pinned: !chat.pinned },
                "PATCH",
              )
            )
              toast.success(chat.pinned ? "Chat unpinned" : "Chat pinned", {
                description: chat.title,
              });
          }}
        >
          {chat.pinned ? <PinOff /> : <Pin />}
          {chat.pinned ? "Unpin" : "Pin"}
        </DropdownMenuItem>
        {projects && (
          <DropdownMenuSub>
            <DropdownMenuSubTrigger>
              <FolderInput />
              Move to project
            </DropdownMenuSubTrigger>
            <DropdownMenuPortal>
              <DropdownMenuSubContent className="project-menu">
                {projects
                  .filter((project) => project.id !== chat.folder_id)
                  .map((project) => (
                    <DropdownMenuItem
                      key={project.id}
                      onSelect={() => void move(project)}
                    >
                      <ProjectIcon look={project} />
                      <span>{project.name}</span>
                    </DropdownMenuItem>
                  ))}
                <DropdownMenuItem
                  onSelect={() => {
                    ui.set({ sidebar: false });
                    openProject({ kind: "new", chat });
                  }}
                >
                  <Plus />
                  New project…
                </DropdownMenuItem>
                {chat.folder_id && (
                  <>
                    <DropdownMenuSeparator />
                    <DropdownMenuItem onSelect={() => void move(null)}>
                      <FolderMinus />
                      <span>Remove from {chat.folder_name ?? "project"}</span>
                    </DropdownMenuItem>
                  </>
                )}
              </DropdownMenuSubContent>
            </DropdownMenuPortal>
          </DropdownMenuSub>
        )}
        <DropdownMenuSeparator />
        {onRoutine && (
          <DropdownMenuItem
            onSelect={() => {
              ui.set({ sidebar: false });
              onRoutine();
            }}
          >
            {routine === "watch" ? <Eye /> : <CalendarClock />}
            {routine === "watch"
              ? "Edit watch…"
              : routine
                ? "Edit schedule…"
                : "Repeat on a schedule…"}
          </DropdownMenuItem>
        )}
        {(["md", "json"] as const).map((format) => (
          <DropdownMenuItem
            key={format}
            onSelect={() => {
              ui.set({ sidebar: false });
              setAction({
                chat,
                kind: format === "md" ? "export-md" : "export-json",
              });
            }}
          >
            {format === "md" ? <FileDown /> : <FileBraces />}
            Export {format === "md" ? "Markdown" : "JSON"}
          </DropdownMenuItem>
        ))}
        <DropdownMenuSeparator />
        <DropdownMenuItem
          variant="destructive"
          onSelect={() => {
            ui.set({ sidebar: false });
            setAction({ chat, kind: "delete" });
          }}
        >
          <Trash2 />
          Delete
        </DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}
