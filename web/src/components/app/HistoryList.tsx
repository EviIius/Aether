import {
  useEffect,
  useState,
  type Dispatch,
  type ReactNode,
  type SetStateAction,
} from "react";
import { useNavigate } from "react-router";
import type { Chat } from "@/lib/api";
import { useUI } from "@/stores/ui";
import { Search, X } from "lucide-react";
import { ChatList } from "./ChatList";
import { WorkspaceNavigation } from "./WorkspaceNavigation";
export function HistoryList({
  projects,
  activeChats,
  routineChats,
  watchChats,
  search,
  setSearch,
  history,
  historyItems,
  chatId,
  menu,
  ui,
  over = false,
  settled = false,
}: {
  projects?: ReactNode;
  activeChats?: string[];
  routineChats?: string[];
  watchChats?: string[];
  search: string;
  setSearch: Dispatch<SetStateAction<string>>;
  history: {
    isLoading: boolean;
    hasNextPage: boolean;
    isFetchingNextPage: boolean;
    fetchNextPage: () => Promise<unknown>;
  };
  historyItems: Chat[];
  chatId?: string;
  menu: (chat: Chat) => ReactNode;
  ui: ReturnType<typeof useUI.getState>;
  /** In the slide-over, which has its own New chat button. */
  over?: boolean;
  /** The chats listed are the ones for the words typed, not for the ones before. */
  settled?: boolean;
}) {
  const navigate = useNavigate();
  // Enter opens the first chat found, as soon as the list is the one for these words.
  const [openFirst, setOpenFirst] = useState(false);
  const first = historyItems[0]?.id;
  useEffect(() => {
    if (!openFirst || !settled) return;
    setOpenFirst(false);
    if (first) navigate(`/c/${first}`);
  }, [openFirst, settled, first, navigate]);
  return (
    <>
      <WorkspaceNavigation
        close={() => ui.set({ sidebar: false })}
        newChat={over ? undefined : "/"}
        search={
          // Looks like the other places until you type in it.
          <label className="side-row side-search">
            <Search aria-hidden />
            <input
              aria-label="Search history"
              placeholder="Search chats"
              enterKeyHint="search"
              value={search}
              onChange={(e) => {
                setOpenFirst(false);
                setSearch(e.target.value);
              }}
              onKeyDown={(e) => {
                if (!search || e.nativeEvent.isComposing) return;
                if (e.key === "Escape") {
                  e.stopPropagation();
                  setSearch("");
                } else if (e.key === "Enter") {
                  // On a phone the key only puts the keyboard away, so you see the results.
                  if (over) e.currentTarget.blur();
                  else setOpenFirst(true);
                }
              }}
            />
            {search ? (
              <button
                type="button"
                aria-label="Clear search"
                onClick={() => setSearch("")}
              >
                <X aria-hidden />
              </button>
            ) : (
              <kbd aria-hidden>⌘K</kbd>
            )}
          </label>
        }
      />
      <div className="side-scroll">
        {!search && projects}
        {history.isLoading ? (
          <div
            role="status"
            aria-label="Loading chats"
            className="space-y-3 p-3"
          >
            <div className="skeleton h-9" />
            <div className="skeleton h-9" />
            <div className="skeleton h-9" />
          </div>
        ) : historyItems.length ? (
          <ChatList
            activeChats={activeChats}
            routineChats={routineChats}
            watchChats={watchChats}
            chats={historyItems}
            selected={chatId}
            search={search}
            menu={menu}
            onOpen={() => ui.set({ sidebar: false })}
            hasNext={history.hasNextPage}
            onNext={() => {
              if (!history.isFetchingNextPage) void history.fetchNextPage();
            }}
          />
        ) : (
          <p className="p-3 text-sm text-fg-3">
            {search ? "No chats found" : "No chats yet"}
          </p>
        )}
      </div>
    </>
  );
}
