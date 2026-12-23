import {
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
  type ReactNode,
} from "react";
import { useInfiniteQuery } from "@tanstack/react-query";
import { ChevronRight, Files, Pencil, Plus, ScrollText } from "lucide-react";
import { Link } from "react-router";
import { IconButton } from "@/components/app/IconButton";
import { Button } from "@/components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { Loading } from "@/components/ui/loading";
import { useProject, useProjectFiles } from "@/hooks/useProject";
import { api, ApiError, type Chat } from "@/lib/api";
import type { components } from "@/lib/api-types";
import { lately, type Project } from "@/lib/projects";
import { openProject } from "@/stores/projects";
import { ProjectFiles, WAYS, useFilePicker } from "./ProjectFiles";
import { ProjectIcon } from "./ProjectIcon";
import { ProjectMenu } from "./ProjectMenu";

/** The width at which instructions and files stand beside the chats. */
const BESIDE = 860;

/** The chats of a project, newest first. The side menu and its page ask for the same list. */
export function useProjectChats(id: string, enabled = true) {
  return useInfiniteQuery({
    queryKey: ["folder-chats", id],
    initialPageParam: "",
    enabled,
    queryFn: ({ pageParam }) =>
      api<components["schemas"]["ChatList"]>(
        `/chats?folder=${encodeURIComponent(id)}${pageParam ? "&cursor=" + encodeURIComponent(pageParam) : ""}`,
      ),
    getNextPageParam: (last) => last.next_cursor ?? undefined,
  });
}

/** A project's own page: start a chat in it, find the ones that are there, and see what they
 * all know. On a computer its instructions and files stand beside the chats; on a phone they
 * are two rows, and the message box is by the thumb. */
export function ProjectPage({
  id,
  composer,
  docked,
  menu,
  activeChats = [],
  onHome,
  onTitleAway,
}: {
  id: string;
  composer: ReactNode;
  /** The message box stays at the bottom (phones). */
  docked: boolean;
  menu: (chat: Chat) => ReactNode;
  activeChats?: string[];
  /** The project is gone, or never was. */
  onHome: () => void;
  /** Whether the name has scrolled out of sight. */
  onTitleAway?: (away: boolean) => void;
}) {
  const project = useProject(id);
  const page = useRef<HTMLElement>(null);
  const [beside, setBeside] = useState(!docked);
  useLayoutEffect(() => {
    const el = page.current;
    if (!el) return;
    const fit = () => setBeside(el.clientWidth >= BESIDE);
    fit();
    const watch = new ResizeObserver(fit);
    watch.observe(el);
    return () => watch.disconnect();
  }, []);
  const name = useRef<HTMLHeadingElement>(null);
  const known = !!project.data;
  useEffect(() => {
    if (!onTitleAway || !name.current) return;
    const watch = new IntersectionObserver(([entry]) =>
      onTitleAway(!entry!.isIntersecting),
    );
    watch.observe(name.current);
    return () => {
      watch.disconnect();
      onTitleAway(false);
    };
  }, [known, onTitleAway]);
  const gone =
    project.error instanceof ApiError && project.error.code === "not_found";
  const box = <div className="project-ask">{composer}</div>;
  return (
    <section
      ref={page}
      className="project-page"
      data-docked={docked || undefined}
      data-beside={beside || undefined}
      aria-label={project.data?.name ?? "Project"}
    >
      <div className="project-stage">
        {gone || (project.isError && !project.data) ? (
          <div className="project-gone" role="alert">
            <p>
              {gone
                ? "This project isn’t here any more."
                : "Couldn’t open this project."}
            </p>
            <Button
              variant="outline"
              onClick={() => (gone ? onHome() : void project.refetch())}
            >
              {gone ? "Go to Home" : "Try again"}
            </Button>
          </div>
        ) : (
          <div className="project-grid">
            <header className="project-head">
              {project.data ? (
                <>
                  <button
                    type="button"
                    className="project-head-icon"
                    aria-label="Change the name and icon"
                    onClick={() =>
                      openProject({ kind: "look", project: project.data })
                    }
                  >
                    <ProjectIcon look={project.data} tile />
                  </button>
                  <h1 ref={name}>{project.data.name}</h1>
                  {!docked && (
                    <ProjectMenu project={project.data} onDeleted={onHome} />
                  )}
                </>
              ) : (
                <Loading label="Loading the project…" rows={1} height="h-12" />
              )}
            </header>
            {beside ? (
              <aside className="project-side" aria-label="What its chats know">
                {project.data ? (
                  <>
                    <Instructions project={project.data} />
                    <FilesCard project={project.data} />
                  </>
                ) : (
                  <Loading label="Loading its files…" height="h-24" rows={2} />
                )}
              </aside>
            ) : (
              <Rows project={project.data} />
            )}
            <div className="project-main">
              {!docked && box}
              <Chats
                id={id}
                menu={menu}
                activeChats={activeChats}
                docked={docked}
              />
            </div>
          </div>
        )}
      </div>
      {docked && !gone && <div className="composer-row">{composer}</div>}
    </section>
  );
}

/** On a phone, and beside an open panel: each opens its sheet. */
function Rows({ project }: { project?: Project }) {
  const files = project?.documents?.length ?? 0;
  const rows = [
    {
      kind: "instructions",
      label: "Instructions",
      Icon: ScrollText,
      value: project?.instructions || "None yet",
    },
    {
      kind: "files",
      label: "Files",
      Icon: Files,
      value: files ? files.toLocaleString() : "None yet",
    },
  ] as const;
  return (
    <div className="inset-group project-rows">
      {rows.map(({ kind, label, Icon, value }) => (
        <button
          key={kind}
          type="button"
          className="drawer-row"
          disabled={!project}
          onClick={() => openProject({ kind, id: project!.id })}
        >
          <Icon aria-hidden />
          <span>{label}</span>
          <span className="project-row-value">{project ? value : ""}</span>
          <ChevronRight aria-hidden />
        </button>
      ))}
    </div>
  );
}

function Instructions({ project }: { project: Project }) {
  const open = () => openProject({ kind: "instructions", id: project.id });
  return (
    <section className="project-card" aria-label="Instructions">
      <header>
        <h2>Instructions</h2>
        <IconButton
          label={
            project.instructions ? "Edit instructions" : "Add instructions"
          }
          onClick={open}
        >
          {project.instructions ? <Pencil /> : <Plus />}
        </IconButton>
      </header>
      <button
        type="button"
        className="project-card-words"
        data-empty={!project.instructions || undefined}
        onClick={open}
      >
        {project.instructions ||
          "Tell Aether what it should know, and how to answer in this project."}
      </button>
    </section>
  );
}

function FilesCard({ project }: { project: Project }) {
  const actions = useProjectFiles(project.id);
  const { choose, picker } = useFilePicker(actions.upload);
  return (
    <section className="project-card" aria-label="Files">
      <header>
        <h2>Files</h2>
        <DropdownMenu modal={false}>
          <DropdownMenuTrigger asChild>
            <IconButton label="Add files to the project">
              <Plus />
            </IconButton>
          </DropdownMenuTrigger>
          <DropdownMenuContent align="end">
            {WAYS.map(({ id, label, Icon }) => (
              <DropdownMenuItem
                key={id}
                onSelect={() =>
                  id === "upload"
                    ? choose()
                    : openProject({ kind: "files", id: project.id, view: id })
                }
              >
                <Icon />
                {label}
              </DropdownMenuItem>
            ))}
          </DropdownMenuContent>
        </DropdownMenu>
        {picker}
      </header>
      <ProjectFiles
        project={project}
        empty={
          <button type="button" className="project-drop" onClick={choose}>
            <Files aria-hidden />
            Drop files here, or choose some. Every chat of the project has them.
          </button>
        }
      />
    </section>
  );
}

function Chats({
  id,
  menu,
  activeChats,
  docked,
}: {
  id: string;
  menu: (chat: Chat) => ReactNode;
  activeChats: string[];
  docked: boolean;
}) {
  const chats = useProjectChats(id);
  const items = chats.data?.pages.flatMap((page) => page.items) ?? [];
  const end = useRef<HTMLDivElement>(null);
  const { hasNextPage, isFetchingNextPage, fetchNextPage } = chats;
  useEffect(() => {
    if (!end.current || !hasNextPage) return;
    const watch = new IntersectionObserver((entries) => {
      if (entries.some((entry) => entry.isIntersecting) && !isFetchingNextPage)
        void fetchNextPage();
    });
    watch.observe(end.current);
    return () => watch.disconnect();
  }, [hasNextPage, isFetchingNextPage, fetchNextPage]);
  if (chats.isPending)
    return <Loading label="Loading its chats…" height="h-14" />;
  if (chats.isError && !items.length)
    return (
      <p role="alert" className="project-empty">
        Couldn’t load its chats.{" "}
        <button type="button" onClick={() => void chats.refetch()}>
          Try again
        </button>
      </p>
    );
  if (!items.length)
    return (
      <p className="project-empty">
        No chats yet. What you ask {docked ? "below" : "above"} starts one here,
        and any chat can move in from its ⋯ menu.
      </p>
    );
  return (
    <section aria-label="Chats in this project">
      <ul className="project-chats">
        {items.map((chat) => (
          <li key={chat.id} className="project-chat">
            <Link to={`/c/${chat.id}`}>
              <b>{chat.title}</b>
              {chat.snippet && <span>{chat.snippet}</span>}
            </Link>
            {activeChats.includes(chat.id) ? (
              <span
                data-slot="run-dot"
                role="img"
                aria-label="Generating response"
              />
            ) : (
              <time dateTime={chat.updated_at}>{lately(chat.updated_at)}</time>
            )}
            {menu(chat)}
          </li>
        ))}
      </ul>
      <div ref={end} className="h-1" />
    </section>
  );
}
