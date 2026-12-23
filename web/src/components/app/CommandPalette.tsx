import { useUI } from "@/stores/ui";
import { useEffect, useRef, useState } from "react";
import { useInfiniteQuery } from "@tanstack/react-query";
import {
  AudioLines,
  FileText,
  FolderPlus,
  Globe,
  Keyboard,
  Moon,
  Plus,
  Settings,
  SlidersHorizontal,
  X,
  Layers,
  BookOpen,
  Images,
  Files,
  PanelsTopLeft,
  CalendarClock,
} from "lucide-react";
import { api, type Chat } from "@/lib/api";
import type { components } from "@/lib/api-types";
import type { Folder } from "@/lib/projects";
import { ProjectIcon } from "@/components/projects/ProjectIcon";
import {
  Dialog,
  DialogContent,
  DialogTitle,
  DialogDescription,
} from "@/components/ui/dialog";
import {
  Command,
  CommandInput,
  CommandList,
  CommandGroup,
  CommandItem,
} from "@/components/ui/command";
import { IconButton } from "./IconButton";
import { Button } from "@/components/ui/button";
export type PaletteActions = {
  images?: () => void;
  files?: () => void;
  meetings?: () => void;
  scheduled?: () => void;
  toggleLibrary?: () => void;
  applyPreset?: () => void;
  newChat: () => void;
  newProject?: () => void;
  switchModel: () => void;
  toggleSearch: () => void;
  chatSettings: () => void;
  settings: () => void;
  toggleTheme: () => void;
  shortcuts: () => void;
};
export function CommandPalette({
  open,
  onOpenChange,
  actions,
  onChat,
  projects = [],
  onProject,
  searchDisabled,
  libraryDisabled,
  previewChats,
  previewState,
  chatActionsDisabled = false,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  actions: PaletteActions;
  onChat: (chat: Chat) => void;
  /** Found by name, once there's something typed. */
  projects?: Folder[];
  onProject?: (project: Folder) => void;
  searchDisabled?: boolean;
  libraryDisabled?: boolean;
  previewChats?: Chat[];
  previewState?: "loading" | "error" | "empty";
  chatActionsDisabled?: boolean;
}) {
  const inputRef = useRef<HTMLInputElement>(null);
  const [text, setText] = useState("");
  const [query, setQuery] = useState("");
  useEffect(() => {
    if (!open) {
      setText("");
      setQuery("");
    }
  }, [open]);
  useEffect(() => {
    const timer = setTimeout(() => setQuery(text.trim()), 200);
    return () => clearTimeout(timer);
  }, [text]);
  const history = useInfiniteQuery({
    queryKey: ["palette-chats", query],
    initialPageParam: "",
    queryFn: ({ pageParam }) =>
      api<components["schemas"]["ChatList"]>(
        "/chats?q=" +
          encodeURIComponent(query) +
          (pageParam ? "&cursor=" + encodeURIComponent(pageParam) : ""),
      ),
    getNextPageParam: (last) => last.next_cursor ?? undefined,
    enabled: open && !previewChats,
    staleTime: 0,
  });
  const commands = (
    previewState === "empty"
      ? []
      : [
          { label: "New chat", icon: Plus, action: actions.newChat },
          ...(actions.newProject
            ? [
                {
                  label: "New project…",
                  icon: FolderPlus,
                  action: actions.newProject,
                },
              ]
            : []),
          { label: "Switch model…", icon: Layers, action: actions.switchModel },
          {
            label: "Toggle web search",
            icon: Globe,
            action: actions.toggleSearch,
            disabled: searchDisabled,
          },
          {
            label: "Chat controls",
            icon: SlidersHorizontal,
            action: actions.chatSettings,
          },
          ...(actions.toggleLibrary
            ? [
                {
                  label: "Toggle library",
                  icon: BookOpen,
                  action: actions.toggleLibrary,
                  disabled: libraryDisabled,
                },
              ]
            : []),
          ...(actions.applyPreset
            ? [
                {
                  label: "Apply preset…",
                  icon: SlidersHorizontal,
                  action: actions.applyPreset,
                },
              ]
            : []),
          { label: "Settings", icon: Settings, action: actions.settings },
          { label: "Toggle theme", icon: Moon, action: actions.toggleTheme },
          {
            label: "Keyboard shortcuts",
            icon: Keyboard,
            action: actions.shortcuts,
          },
        ]
  ).filter((item) =>
    item.label.toLocaleLowerCase().includes(text.toLocaleLowerCase().trim()),
  );
  const chatActions = new Set([
    "Switch model…",
    "Toggle web search",
    "Chat controls",
    "Toggle library",
    "Apply preset…",
  ]);
  const destinations = [
    { label: "Files", icon: Files, action: actions.files },
    { label: "Meetings", icon: AudioLines, action: actions.meetings },
    { label: "Scheduled", icon: CalendarClock, action: actions.scheduled },
    { label: "Images", icon: Images, action: actions.images },
    {
      label: "Aether's browser",
      icon: PanelsTopLeft,
      action: () => useUI.getState().set({ command: false, browser: true }),
    },
  ].filter(
    (item) =>
      item.action &&
      item.label.toLocaleLowerCase().includes(text.toLocaleLowerCase().trim()),
  );
  const words = text.toLocaleLowerCase().trim();
  const named = words
    ? projects
        .filter((project) => project.name.toLocaleLowerCase().includes(words))
        .slice(0, 5)
    : [];
  const chats =
    text !== query && !previewChats
      ? []
      : previewChats
        ? previewChats.filter((chat) =>
            chat.title.toLocaleLowerCase().includes(query.toLocaleLowerCase()),
          )
        : (history.data?.pages.flatMap((page) => page.items) ?? []);
  const choose = (action: () => void) => {
    onOpenChange(false);
    requestAnimationFrame(action);
  };
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent
        onOpenAutoFocus={(event) => {
          event.preventDefault();
          inputRef.current?.focus();
        }}
        showCloseButton={false}
        className="flex flex-col gap-0 overflow-clip p-0"
      >
        <DialogTitle className="sr-only">Command palette</DialogTitle>
        <DialogDescription className="sr-only">
          Search chats or run a command
        </DialogDescription>
        <IconButton
          label="Close command palette"
          className="palette-close absolute right-2 top-2 z-10"
          onClick={() => onOpenChange(false)}
        >
          <X />
        </IconButton>
        <Command shouldFilter={false} className="min-h-0">
          <CommandInput
            ref={inputRef}
            aria-label="Search chats and actions"
            placeholder="Search chats or run a command…"
            value={text}
            onValueChange={setText}
          />
          <CommandList className="min-h-0 max-h-[min(380px,45dvh)] p-2">
            {destinations.length > 0 && (
              <CommandGroup heading="Go to">
                {destinations.map((item) => {
                  const { label, icon: Icon, action } = item;
                  const identity = label;
                  return (
                    <CommandItem
                      key={identity}
                      value={identity}
                      className="min-h-11"
                      onSelect={() => choose(action!)}
                    >
                      <Icon className="size-4" />
                      {label}
                    </CommandItem>
                  );
                })}
              </CommandGroup>
            )}
            {named.length > 0 && (
              <CommandGroup heading="Projects">
                {named.map((project) => (
                  <CommandItem
                    key={project.id}
                    value={project.id}
                    className="min-h-11"
                    onSelect={() => choose(() => onProject?.(project))}
                  >
                    <ProjectIcon look={project} />
                    {project.name}
                  </CommandItem>
                ))}
              </CommandGroup>
            )}
            {commands.length > 0 && (
              <CommandGroup heading="Actions">
                {commands.map(({ label, icon: Icon, action, disabled }) => (
                  <CommandItem
                    className="min-h-11"
                    key={label}
                    value={label}
                    disabled={
                      disabled ||
                      (chatActionsDisabled && chatActions.has(label))
                    }
                    onSelect={() => choose(action)}
                  >
                    <Icon />
                    <span>{label}</span>
                    <kbd
                      aria-hidden="true"
                      className="ml-auto text-xs text-fg-3"
                    >
                      {
                        {
                          "New chat": "⌘⇧O",

                          "Chat controls": "⌘⇧>",
                          Settings: "⌘,",
                          Shortcuts: "⌘/",
                        }[label]
                      }
                    </kbd>
                  </CommandItem>
                ))}
              </CommandGroup>
            )}
            {(previewState === "loading" ||
              (!previewChats && history.isFetching)) && (
              <CommandItem
                disabled
                value="searching"
                className="p-3 text-sm text-fg-2"
              >
                Searching chats…
              </CommandItem>
            )}
            {(previewState === "error" ||
              (!previewChats && history.isError)) && (
              <CommandItem
                disabled
                value="search-error"
                className="p-3 text-sm"
              >
                Couldn't search chats.
              </CommandItem>
            )}
            {chats.length > 0 && (
              <CommandGroup heading="Chats">
                {chats.map((chat) => (
                  <CommandItem
                    className="min-h-11 items-start"
                    key={chat.id}
                    value={chat.id}
                    onSelect={() => choose(() => onChat(chat))}
                  >
                    <FileText />
                    <span className="min-w-0">
                      <span className="block truncate">
                        {chat.title}
                        {chat.folder_name && (
                          <span className="ml-2 text-xs text-fg-3">
                            · {chat.folder_name}
                          </span>
                        )}
                      </span>
                      {chat.snippet && (
                        <span className="block line-clamp-2 text-xs text-fg-2">
                          {chat.snippet}
                        </span>
                      )}
                    </span>
                  </CommandItem>
                ))}
              </CommandGroup>
            )}
            {!commands.length &&
              !named.length &&
              !chats.length &&
              (!previewState || previewState === "empty") &&
              (previewChats || (!history.isFetching && !history.isError)) && (
                <CommandItem
                  disabled
                  value="no-results"
                  className="justify-center p-6 text-sm text-fg-2"
                >
                  No chats or actions found
                </CommandItem>
              )}
            {history.hasNextPage && (
              <CommandItem
                className="min-h-11"
                value="more-chats"
                onSelect={() => void history.fetchNextPage()}
              >
                More chats
              </CommandItem>
            )}
          </CommandList>
        </Command>
        {(previewState === "error" || (!previewChats && history.isError)) && (
          <div role="alert" className="border-t border-line p-3 text-sm">
            <p className="sr-only">Couldn't search chats.</p>
            <Button
              variant="outline"
              onClick={() => {
                if (previewChats) return;
                void history.refetch();
              }}
            >
              Retry
            </Button>
          </div>
        )}
        {(previewState === "loading" ||
          (!previewChats && history.isFetching)) && (
          <p role="status" className="sr-only">
            Searching chats…
          </p>
        )}
      </DialogContent>
    </Dialog>
  );
}
