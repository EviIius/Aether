import {
  PanelLeftClose,
  PanelLeftOpen,
  Search,
  Settings,
  SquarePen,
  Ellipsis,
} from "lucide-react";
import { Link } from "react-router";
import { useUI } from "@/stores/ui";
import { IconButton } from "./IconButton";
import { Button } from "@/components/ui/button";
import { fixtureTitles } from "@/design/fixtures";
import config from "../../../../shared/config.json";
import { WorkspaceNavigation } from "./WorkspaceNavigation";
export type SidebarState = "ready" | "loading" | "empty" | "search" | "error";
/** Places, then chats. Beside the chat on a computer (or a strip of icons), and a
 * slide-over on a phone or tablet, where New chat and Settings sit by the thumb. */
export function Sidebar({
  collapsed = false,
  state = "ready",
  close,
  history,
}: {
  collapsed?: boolean;
  state?: SidebarState;
  /** Closes the slide-over; only given there. */
  close?: () => void;
  history?: import("react").ReactNode;
}) {
  const { set } = useUI();
  const newChat = history !== undefined ? "/" : "/design/chat";
  const openSettings = () => {
    set({ settings: true });
    close?.();
  };
  const toggle = (
    <IconButton
      label={collapsed ? "Expand sidebar" : "Collapse sidebar"}
      onClick={() => (close ? close() : set({ collapsed: !collapsed }))}
    >
      {collapsed ? <PanelLeftOpen /> : <PanelLeftClose />}
    </IconButton>
  );
  if (collapsed)
    return (
      <div className="side" data-collapsed="">
        <header className="side-head">{toggle}</header>
        <WorkspaceNavigation
          collapsed
          close={close}
          newChat={newChat}
          search={
            <IconButton
              label="Search chats"
              onClick={() => {
                set({ command: true });
                close?.();
              }}
            >
              <Search />
            </IconButton>
          }
        />
        <nav aria-label="Chat history" className="side-scroll" />
        <footer className="side-foot">
          <IconButton label="Settings" onClick={openSettings}>
            <Settings />
          </IconButton>
        </footer>
      </div>
    );
  return (
    <div className="side" data-over={close ? "" : undefined}>
      <header className="side-head">
        <span className="side-brand">{config.APP_NAME}</span>
        {toggle}
      </header>
      <nav aria-label="Chat history" className="side-lists">
        {history !== undefined ? (
          history
        ) : (
          <>
            <WorkspaceNavigation
              close={close}
              newChat={close ? undefined : newChat}
            />
            <div className="side-scroll">
              <FixtureHistory state={state} close={close} />
            </div>
          </>
        )}
      </nav>
      <footer className="side-foot">
        {close ? (
          <>
            <IconButton
              label="Settings"
              className="side-settings"
              onClick={openSettings}
            >
              <Settings />
            </IconButton>
            <Button asChild className="side-new">
              <Link to={newChat} onClick={close} aria-label="New chat">
                <SquarePen aria-hidden />
                New chat
              </Link>
            </Button>
          </>
        ) : (
          <button
            type="button"
            className="side-row"
            aria-label="Settings"
            onClick={openSettings}
          >
            <Settings aria-hidden />
            <span>Settings</span>
          </button>
        )}
      </footer>
    </div>
  );
}
/** Invented chats for the design pages. */
function FixtureHistory({
  state,
  close,
}: {
  state: SidebarState;
  close?: () => void;
}) {
  if (state === "loading")
    return (
      <div className="space-y-3 p-2" role="status" aria-label="Loading chats">
        <div className="skeleton h-9" />
        <div className="skeleton h-9" />
      </div>
    );
  if (state === "empty") return <p className="p-3 text-fg-2">No chats yet</p>;
  if (state === "error")
    return (
      <div className="p-3 text-danger">
        Couldn’t load chats<Button variant="ghost">Retry</Button>
      </div>
    );
  const row = (title: string, current = false) => (
    <div
      key={title}
      data-slot="history-row"
      data-current={current || undefined}
      className="chat-row"
    >
      <Link to="/design/chat/fixture" onClick={close}>
        {state === "search" ? (
          <>
            <mark className="bg-brand-soft text-fg">{title.split(" ")[0]}</mark>
            {title.slice(title.indexOf(" "))}
          </>
        ) : (
          title
        )}
      </Link>
      <span className="icon-button grid place-items-center" aria-hidden="true">
        <Ellipsis className="size-4" />
      </span>
    </div>
  );
  return (
    <>
      <p data-slot="history-group">
        {state === "search" ? "Search results" : "Today"}
      </p>
      {fixtureTitles.map((title, index) => row(title, index === 0))}
      <p data-slot="history-group">Yesterday</p>
      {row("A fresh perspective")}
    </>
  );
}
