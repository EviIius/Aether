import type { FolderAction } from "./FolderDialog";
import type { Folder } from "@/lib/api";
import type { Dispatch, ReactNode, SetStateAction } from "react";
import {
  CalendarClock,
  Eye,
  Ellipsis,
  FileBraces,
  FileDown,
  FolderInput,
  PenLine,
  Pin,
  PinOff,
  Trash2,
} from "lucide-react";
import { toast } from "sonner";
import type { Chat } from "@/lib/api";
import type { Routine } from "@/lib/routines";
import { useUI } from "@/stores/ui";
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
  folders = [],
  onFolderAction,
  chat,
  ui,
  mutate,
  setAction,
  routine,
  onRoutine,
  first,
  marked = false,
}: {
  folders?: Folder[];
  onFolderAction?: (action: FolderAction) => void;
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
        {onFolderAction && (
          <DropdownMenuSub>
            <DropdownMenuSubTrigger>
              <FolderInput />
              Move to folder
            </DropdownMenuSubTrigger>
            <DropdownMenuPortal>
              <DropdownMenuSubContent className="max-h-72 max-w-[calc(100vw-2rem)] overflow-y-auto">
                {folders.map((folder) => (
                  <DropdownMenuItem
                    key={folder.id}
                    disabled={chat.folder_id === folder.id}
                    onSelect={() =>
                      void mutate(
                        "/chats/" + chat.id,
                        { folder_id: folder.id },
                        "PATCH",
                      )
                    }
                  >
                    {folder.name}
                  </DropdownMenuItem>
                ))}
                <DropdownMenuItem
                  onSelect={() => onFolderAction({ kind: "create", chat })}
                >
                  New folder…
                </DropdownMenuItem>
                <DropdownMenuItem
                  disabled={!chat.folder_id}
                  onSelect={() =>
                    void mutate(
                      "/chats/" + chat.id,
                      { folder_id: null },
                      "PATCH",
                    )
                  }
                >
                  Remove from folder
                </DropdownMenuItem>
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
