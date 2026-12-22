import { createContext, useContext, type ReactNode } from "react";
import { Link, useLocation } from "react-router";
import { Files, Inbox, SquarePen } from "lucide-react";
import { waitingLabel } from "@/lib/inbox";
import { IconButton } from "./IconButton";

export const WorkspaceContext = createContext<{
  chatPath: string;
  modelKey?: string;
  /** How many things wait for you on Home (memory, form values, notes). */
  waiting?: number;
}>({ chatPath: "/" });
export const useWorkspace = () => useContext(WorkspaceContext);

/** The places at the top of the sidebar: one flat list, each an icon and a word. */
export function WorkspaceNavigation({
  collapsed = false,
  close,
  newChat,
  search,
}: {
  collapsed?: boolean;
  close?: () => void;
  /** Where New chat goes. Left out in the slide-over, which has its own button for it. */
  newChat?: string;
  search?: ReactNode;
}) {
  const { pathname } = useLocation();
  const navigation = useWorkspace();
  const waiting = navigation.waiting ?? 0;
  const filesOpen = pathname === "/files" || pathname.startsWith("/files/");
  const place = (label: string, link: ReactNode) =>
    collapsed ? (
      <IconButton key={label} label={label} asChild>
        {link}
      </IconButton>
    ) : (
      <div key={label}>{link}</div>
    );
  return (
    <nav aria-label="Workspace" className="side-places">
      {newChat &&
        place(
          "New chat",
          <Link
            to={newChat}
            onClick={close}
            aria-label="New chat"
            className="side-row"
          >
            <SquarePen aria-hidden />
            {!collapsed && <span>New chat</span>}
          </Link>,
        )}
      {search}
      {waiting > 0 &&
        place(
          waitingLabel(waiting),
          <Link
            to="/"
            onClick={close}
            data-slot="waiting-link"
            aria-label={waitingLabel(waiting)}
            className="side-row waiting-nav"
          >
            <Inbox aria-hidden />
            {collapsed ? (
              <span className="waiting-dot" aria-hidden>
                {waiting > 9 ? "9+" : waiting}
              </span>
            ) : (
              <>
                <span>Waiting for you</span>
                <span className="waiting-count" aria-hidden>
                  {waiting.toLocaleString()}
                </span>
              </>
            )}
          </Link>,
        )}
      {/* Pictures live in their chats; the page that lists them all is under
          Settings › Data (Jake, 21 December 2026). */}
      {place(
        "Files",
        <Link
          to="/files"
          aria-label="Files"
          state={navigation}
          onClick={close}
          aria-current={filesOpen ? "page" : undefined}
          className="side-row"
        >
          <Files aria-hidden />
          {!collapsed && <span>Files</span>}
        </Link>,
      )}
    </nav>
  );
}
