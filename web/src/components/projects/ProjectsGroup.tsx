import { useState, type ReactNode } from "react";
import { ChevronRight, Plus } from "lucide-react";
import { Link } from "react-router";
import { ChatList } from "@/components/app/ChatList";
import { IconButton } from "@/components/app/IconButton";
import { Button } from "@/components/ui/button";
import {
  Collapsible,
  CollapsibleContent,
  CollapsibleTrigger,
} from "@/components/ui/collapsible";
import { Loading } from "@/components/ui/loading";
import type { Chat } from "@/lib/api";
import { projectPath, type Folder } from "@/lib/projects";
import { openProject } from "@/stores/projects";
import { ProjectIcon } from "./ProjectIcon";
import { ProjectMenu } from "./ProjectMenu";
import { useProjectChats } from "./ProjectPage";

/** Projects listed before "Show all", and chats of one before its page is the place to look. */
const FIRST = 5;
const CHATS = 6;
/** Which ones stay unfolded, for as long as the app is open. */
const unfolded = new Set<string>();

/** The projects in the side menu. A name opens its page; on a computer the icon turns into an
 * arrow under the mouse that unfolds the project's chats in place. */
export function ProjectsGroup({
  projects,
  loading = false,
  failed = false,
  retry,
  menu,
  projectId,
  chat,
  over = false,
  onOpen,
  onDeleted,
  fixture,
}: {
  projects: Folder[];
  loading?: boolean;
  failed?: boolean;
  retry: () => void;
  menu: (chat: Chat) => ReactNode;
  /** The project whose page is open. */
  projectId?: string;
  /** The open chat. */
  chat?: Pick<Chat, "id" | "folder_id">;
  /** In the slide-over: a row only opens its page. */
  over?: boolean;
  onOpen: () => void;
  onDeleted?: (project: Folder) => void;
  fixture?: Chat[] | "loading" | "error";
}) {
  const [all, setAll] = useState(false);
  const here = projectId ?? chat?.folder_id;
  // The one you're in is always among them.
  const shown = projects.filter(
    (project, index) => all || index < FIRST || project.id === here,
  );
  return (
    <section aria-label="Projects" className="side-projects">
      <div className="side-group-head">
        <h2 data-slot="history-group">Projects</h2>
        <IconButton
          label="New project"
          onClick={() => {
            onOpen();
            openProject({ kind: "new" });
          }}
        >
          <Plus />
        </IconButton>
      </div>
      {loading ? (
        <Loading label="Loading projects…" rows={2} className="p-3" />
      ) : failed ? (
        <p role="alert" className="p-3 text-sm text-danger">
          Couldn’t load projects.{" "}
          <Button variant="link" onClick={retry}>
            Try again
          </Button>
        </p>
      ) : !projects.length ? (
        <button
          type="button"
          className="side-row side-first"
          onClick={() => {
            onOpen();
            openProject({ kind: "new" });
          }}
        >
          <Plus aria-hidden />
          <span>New project</span>
        </button>
      ) : (
        <>
          {shown.map((project) => (
            <ProjectRow
              key={project.id}
              project={project}
              open={projectId === project.id}
              {...{ menu, chat, over, onOpen, onDeleted, fixture }}
            />
          ))}
          {projects.length > shown.length || all ? (
            <button
              type="button"
              className="side-more"
              aria-expanded={all}
              onClick={() => setAll(!all)}
            >
              {all ? "Show fewer" : `Show all ${projects.length}`}
            </button>
          ) : null}
        </>
      )}
    </section>
  );
}

function ProjectRow({
  project,
  open,
  menu,
  chat,
  over,
  onOpen,
  onDeleted,
  fixture,
}: {
  project: Folder;
  /** Its page is open. */
  open: boolean;
  menu: (chat: Chat) => ReactNode;
  chat?: Pick<Chat, "id" | "folder_id">;
  over: boolean;
  onOpen: () => void;
  onDeleted?: (project: Folder) => void;
  fixture?: Chat[] | "loading" | "error";
}) {
  const [folded, setFolded] = useState(!unfolded.has(project.id) || over);
  const chats = useProjectChats(project.id, !folded && !fixture);
  const items = (
    Array.isArray(fixture)
      ? fixture
      : (chats.data?.pages.flatMap((page) => page.items) ?? [])
  ).slice(0, CHATS);
  // Folded, the project stands for the chat you're in.
  const inside =
    chat?.folder_id === project.id &&
    (folded || !items.some((item) => item.id === chat.id));
  return (
    <Collapsible
      open={!folded}
      onOpenChange={(next) => {
        setFolded(!next);
        if (next) unfolded.add(project.id);
        else unfolded.delete(project.id);
      }}
    >
      <div
        className="chat-row project-row"
        data-current={open || inside || undefined}
      >
        <Link
          to={projectPath(project.id)}
          aria-label={project.name}
          aria-current={open ? "page" : undefined}
          onClick={onOpen}
        >
          <ProjectIcon look={project} />
          <span>{project.name}</span>
        </Link>
        {!over && (
          <CollapsibleTrigger asChild>
            <button
              type="button"
              className="project-fold"
              aria-label={`${folded ? "Show" : "Hide"} the chats of ${project.name}`}
            >
              <ChevronRight aria-hidden />
            </button>
          </CollapsibleTrigger>
        )}
        <ProjectMenu
          project={project}
          onBefore={onOpen}
          onDeleted={() => onDeleted?.(project)}
        />
      </div>
      <CollapsibleContent className="project-chats-list">
        {fixture === "loading" || (!fixture && chats.isPending) ? (
          <Loading label="Loading its chats…" rows={2} className="p-3" />
        ) : fixture === "error" || (!fixture && chats.isError) ? (
          <p role="alert" className="side-note">
            Couldn’t load its chats.{" "}
            <button type="button" onClick={() => void chats.refetch()}>
              Try again
            </button>
          </p>
        ) : !items.length ? (
          <p className="side-note">No chats yet</p>
        ) : (
          <>
            <ChatList
              chats={items}
              selected={chat?.id}
              search=""
              menu={menu}
              onOpen={onOpen}
              hasNext={false}
              onNext={() => {}}
              grouped={false}
            />
            {project.count > items.length && (
              <Link
                to={projectPath(project.id)}
                className="side-more"
                onClick={onOpen}
              >
                All {project.count.toLocaleString()} chats
              </Link>
            )}
          </>
        )}
      </CollapsibleContent>
    </Collapsible>
  );
}
