import { createContext, useContext } from "react";
import { Link, useLocation } from "react-router";
import { Files, Inbox } from "lucide-react";
import { waitingLabel } from "@/lib/inbox";
import { IconButton } from "./IconButton";

export const WorkspaceContext = createContext<{
  chatPath: string;
  modelKey?: string;
  /** How many things wait for you on Home (memory, form values, notes). */
  waiting?: number;
}>({ chatPath: "/" });
export const useWorkspace = () => useContext(WorkspaceContext);

export function WorkspaceNavigation({
  collapsed = false,
  close,
}: {
  collapsed?: boolean;
  close?: () => void;
}) {
  const { pathname } = useLocation();
  const navigation = useWorkspace();
  const waiting = navigation.waiting ?? 0;
  return (
    <nav aria-label="Workspace" className="mb-4 space-y-1">
      {waiting > 0 &&
        (collapsed ? (
          <IconButton
            label={waitingLabel(waiting)}
            asChild
            className="waiting-nav border-l-2 border-transparent hover:bg-surface-2"
          >
            <Link to="/" onClick={close} data-slot="waiting-link">
              <Inbox className="size-4 shrink-0" />
              <span className="waiting-dot" aria-hidden>
                {waiting > 9 ? "9+" : waiting}
              </span>
            </Link>
          </IconButton>
        ) : (
          <div>
            <Link
              to="/"
              onClick={close}
              data-slot="waiting-link"
              aria-label={waitingLabel(waiting)}
              className="flex min-h-11 items-center gap-3 rounded-md border-l-2 border-transparent px-3 text-sm font-medium hover:bg-surface-2 lg:min-h-10"
            >
              <Inbox className="size-4 shrink-0" />
              <span className="flex-1">Waiting for you</span>
              <span className="waiting-count" aria-hidden>
                {waiting.toLocaleString()}
              </span>
            </Link>
          </div>
        ))}
      {/* Pictures live in their chats; the page that lists them all is under
          Settings › Data (Jake, 21 December 2026). */}
      {[{ path: "/files", label: "Files", Icon: Files }].map(
        ({ path, label, Icon }) => {
          const active = pathname === path || pathname.startsWith(path + "/");
          const style = active
            ? "border-brand bg-surface-3"
            : "border-transparent hover:bg-surface-2";
          const link = (
            <Link
              to={path}
              aria-label={label}
              state={navigation}
              onClick={close}
              aria-current={active ? "page" : undefined}
              className={`flex min-h-11 items-center gap-3 rounded-md border-l-2 px-3 text-sm font-medium lg:min-h-10 ${style}`}
            >
              <Icon className="size-4 shrink-0" />
              {!collapsed && label}
            </Link>
          );
          return collapsed ? (
            <IconButton
              key={path}
              label={label}
              asChild
              className={`border-l-2 ${style}`}
            >
              {link}
            </IconButton>
          ) : (
            <div key={path}>{link}</div>
          );
        },
      )}
    </nav>
  );
}
