import type { ImageComposerCommand } from "@/lib/composer-drafts";
import type { PhotoEditor } from "@/hooks/usePhotoEdit";
import type { PhotoCommand } from "@/components/chat/PhotoEditingHost";
import type { ImageIteration } from "@/components/chat/ImageActions";
import { loadMarkdown } from "@/components/chat/AnswerText";
import { RoutineOffer, WatchOffer } from "@/components/chat/RoutineOffer";
import { askedForLater } from "@/lib/routines";
import { asksToWatch } from "@/lib/watches";
import { openSchedule, useScheduling } from "@/stores/scheduling";
import { WorkspaceContext } from "./WorkspaceNavigation";
import { ProjectIcon } from "@/components/projects/ProjectIcon";
import { ProjectMenu } from "@/components/projects/ProjectMenu";
import { ProjectPage } from "@/components/projects/ProjectPage";
import { ProjectsGroup } from "@/components/projects/ProjectsGroup";
import { useProject, useProjectFiles } from "@/hooks/useProject";
import { draftOwner } from "@/lib/composer-drafts";
import { ChatProject, projectPath, type Folder } from "@/lib/projects";
import { markUnfinished } from "@/lib/pwa";
import { openProject, useProjectSheet } from "@/stores/projects";
import { lazy, Suspense } from "react";
import { OfflineNotice } from "./OfflineNotice";
import { ChatTitle } from "./ChatTitle";
import { failureCopy, failureDetail } from "@/lib/errors";
import { useReadAhead } from "@/hooks/useReadAhead";
import { useSend, useSendState } from "@/hooks/useSend";
import { useChatImages } from "@/hooks/useChatImages";
import { useUploads } from "@/hooks/useUploads";
import { useModelOps } from "@/hooks/useModelOps";
import { useShortcuts } from "@/hooks/useShortcuts";
import { useRoutines } from "@/hooks/useRoutines";
import { RoutineRuns } from "@/lib/routines";
import { ChatMenu } from "./ChatMenu";
import { HistoryList } from "./HistoryList";
import { EmptyState } from "./EmptyState";
import { HomeFeed } from "./HomeFeed";
import { Panels } from "./Panels";
import {
  useEffect,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react";
import { Link, Outlet, useLocation, useMatch, useNavigate } from "react-router";
import {
  useQuery,
  useQueryClient,
  useInfiniteQuery,
  keepPreviousData,
} from "@tanstack/react-query";
import {
  AppWindow,
  ArrowDown,
  SlidersHorizontal,
  SquarePen,
} from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import {
  DropdownMenuItem,
  DropdownMenuSeparator,
} from "@/components/ui/dropdown-menu";
import { MenuLines } from "./MenuLines";
import { CommandPalette } from "./CommandPalette";
import { resolvedTheme } from "@/lib/theme";
import { ChatActionDialog } from "./ChatActionDialog";
import { ModelPicker } from "./ModelPicker";
import { Welcome } from "./Welcome";
import { Sidebar } from "./Sidebar";
import { IconButton } from "./IconButton";
import { Composer } from "@/components/chat/Composer";
import { SpeechBar } from "@/components/speech/SpeechBar";
import { LiveThread } from "@/components/chat/LiveThread";
import { SettingsDialog } from "@/components/settings/SettingsDialog";
import {
  ChatControlsUnavailable,
  LiveChatSettings,
} from "@/components/settings/LiveChatSettings";
import { controlsKey, useControlDrafts } from "@/stores/control-drafts";
import { useUI } from "@/stores/ui";
import { useRuns } from "@/stores/runs";
import { useMediaQuery } from "@/hooks/useMediaQuery";
import {
  api,
  type Bootstrap,
  type Chat,
  type Detail,
  type Inbox,
  type Model,
  type Params,
  type Preset,
} from "@/lib/api";
import {
  fileRef,
  onAskAboutFile,
  onAskAboutRecording,
  type AskedFile,
} from "@/lib/files";
import { asked as askedRecordings, type AskedRecording } from "@/stores/asked";
import type { components } from "@/lib/api-types";
import { detachTranscription, attachRun } from "@/lib/sse";
import { latestLeaf, visiblePath } from "@/lib/tree";
import { followupImage, modelLabel } from "@/lib/chat-presentation";
import { sizeLabel } from "@/lib/context-sizes";
import { speech, useSpeech } from "@/lib/speech/player";
import { talk, useAtHand, useTalk } from "@/lib/talk/talk";
import { useTranscripts } from "@/stores/transcripts";
import { usePreferenceSync } from "@/hooks/usePreferenceSync";
import { useAppEntrance } from "@/hooks/useAppEntrance";
import { useLibraryIndex } from "@/hooks/useLibraryIndex";
import type { Brief } from "@/lib/brief";
import type { Scope } from "@/components/chat/LibraryControl";
import { Loading } from "@/components/ui/loading";
import { aetherApp } from "@/lib/desktop";
const ProjectSheets = lazy(() => import("@/components/projects/ProjectSheets"));
const ScheduleHost = lazy(() => import("@/components/schedule/ScheduleHost"));
const talkCode = () => import("@/components/talk/Talk");
const TalkView = lazy(() =>
  talkCode().then((module) => ({ default: module.TalkView })),
);
const TalkBar = lazy(() =>
  talkCode().then((module) => ({ default: module.TalkBar })),
);
const LiveSettingsPane = lazy(() =>
  import("@/components/settings/LiveSettings").then((module) => ({
    default: module.LiveSettingsPane,
  })),
);
const DropOverlay = lazy(() => import("@/components/chat/DropOverlay"));
const BrowserSheet = lazy(() => import("@/components/browser/BrowserSheet"));
const BrowserPanel = lazy(() => import("@/components/browser/BrowserPanel"));
const ReaderPanel = lazy(() =>
  import("@/components/reader/Reader").then((module) => ({
    default: module.ReaderPanel,
  })),
);
const CraftWindow = lazy(() => import("@/components/craft/CraftWindow"));
const ReaderSheet = lazy(() =>
  import("@/components/reader/Reader").then((module) => ({
    default: module.ReaderSheet,
  })),
);

/** True while `open`, and for `ms` after it turns false (none with reduced motion), so a
 * surface can animate out before it unmounts. */
function useLeaving(open: boolean, ms: number) {
  const [shown, setShown] = useState(open);
  useEffect(() => {
    if (open) {
      setShown(true);
      return;
    }
    const still =
      document.documentElement.dataset.reduceMotion === "always" ||
      window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
    const timer = window.setTimeout(() => setShown(false), still ? 0 : ms);
    return () => window.clearTimeout(timer);
  }, [open, ms]);
  return shown || open;
}
const PhotoEditingHost = lazy(
  () => import("@/components/chat/PhotoEditingHost"),
);
export function LiveAppShell() {
  const ui = useUI(),
    navigate = useNavigate();
  const {
    pathname,
    search: routeSearch,
    state: routeState,
    hash: routeHash,
  } = useLocation();
  useEffect(() => {
    if (routeState?.imageMode)
      navigate(pathname + routeSearch + routeHash, {
        replace: true,
        state: { ...routeState, imageMode: false },
      });
  }, [routeState, pathname, routeSearch, routeHash, navigate]);
  const routeChatId = useMatch("/c/:chatId")?.params.chatId;
  const workspace =
    ["/images", "/files", "/meetings", "/scheduled"].includes(pathname) ||
    pathname.startsWith("/meetings/");
  const routeProjectId = useMatch("/p/:projectId")?.params.projectId;
  const last = useRef({ chat: routeChatId, project: routeProjectId });
  if (!workspace) last.current = { chat: routeChatId, project: routeProjectId };
  // Keep the current chat state alive while a workspace child occupies the main pane.
  const { chat: chatId, project: projectId } = last.current;
  // Whose message this is: a new chat's is kept for each project.
  const owner = draftOwner(chatId, projectId);
  const query = useQueryClient();
  const sendState = useSendState(chatId);
  const { busy, pending, sendError } = sendState;
  // The browser panel stays a moment after closing, to play its way out.
  const browserPanel = useLeaving(ui.browser, 220);
  const readerPanel = useLeaving(!!ui.reader, 220);
  const craftWindow = useLeaving(!!ui.craft, 400);
  const desktop = useMediaQuery("(min-width:1024px)"),
    wide = useMediaQuery("(min-width:1280px)"),
    phone = useMediaQuery("(max-width:639px)");
  const [selected, setSelected] = useState<Model>(),
    [web, setWeb] = useState(false),
    [library, setLibrary] = useState(false),
    [libraryScope, setLibraryScope] = useState<Scope>(null),
    [draftParams, setDraftParams] = useState<Params>({}),
    [search, setSearch] = useState(""),
    [debounced, setDebounced] = useState(""),
    [above, setAbove] = useState(false),
    [scrolled, setScrolled] = useState(false);
  useEffect(() => {
    setScrolled(false);
    setAbove(false);
  }, [chatId]);
  const { modelOperation, loadingModel, operateModel, changeModel } =
    useModelOps({ query, chatId, setSelected });
  const [draftOverridden, setDraftOverridden] = useState(false);
  const [draftPrompt, setDraftPrompt] = useState<string | null>(null);
  const [action, setAction] = useState<{
    chat: Chat;
    kind: "rename" | "delete" | "export-md" | "export-json";
  } | null>(null);
  const projectList = useQuery({
    queryKey: ["folders"],
    queryFn: () => api<Folder[]>("/folders"),
  });
  const project = useProject(projectId);
  const projectFiles = useProjectFiles(projectId ?? "");
  // The project sheets' code comes when one is first opened, and stays for its way out.
  const projectSheet = useProjectSheet((state) => state.key > 0);
  const [titleAway, setTitleAway] = useState(false);
  const scroll = useRef<HTMLDivElement>(null);
  const toEnd = useRef<(() => void) | null>(null);
  const previousChat = useRef(chatId);
  const bootstrap = useQuery({
    queryKey: ["bootstrap"],
    queryFn: () => api<Bootstrap>("/bootstrap"),
    refetchInterval: () => (document.hidden ? false : 30000),
  });
  const settings = bootstrap.data?.settings;
  usePreferenceSync(settings);
  // Reading aloud: how fast, and whether there's a voice.
  useEffect(() => {
    if (settings) speech.prefer(settings);
  }, [settings]);
  const voiceName = useSpeech(
    ({ voices }) =>
      voices?.voices?.find((one) => one.id === voices.voice)?.name,
  );
  const connected = !!bootstrap.data?.connections.length;
  useEffect(() => {
    if (connected) void speech.voices().catch(() => {});
  }, [connected]);
  const libraryIndex = useLibraryIndex(!!bootstrap.data?.features.library);
  const presets = useQuery({
    queryKey: ["presets"],
    queryFn: () => api<Preset[]>("/presets"),
    enabled: !!bootstrap.data,
  });
  const defaultPreset = presets.data?.find(
    (p) => p.id === bootstrap.data?.settings.default_preset_id,
  );
  const effectiveDraftParams = draftOverridden
    ? draftParams
    : (defaultPreset?.params ?? draftParams);
  const effectiveDraftPrompt = draftOverridden
    ? draftPrompt
    : (defaultPreset?.system_prompt ?? draftPrompt);
  const models = useQuery({
    queryKey: ["models"],
    queryFn: async () =>
      (await api<Model[]>("/models")).map((model) => ({
        ...model,
        display_name: modelLabel(model),
      })),
    enabled: !!bootstrap.data?.connections.length,
    refetchInterval: () => (document.hidden ? false : 30000),
  });
  useEffect(() => {
    if (
      !bootstrap.data ||
      (bootstrap.data.connections.length && models.isPending)
    )
      return;
    if (performance.getEntriesByName("workbench:interactive").length) return;
    performance.mark("workbench:interactive");
    performance.measure("workbench:time-to-interactive", {
      start: 0,
      end: performance.now(),
    });
  }, [bootstrap.data, models.isPending]);
  const detail = useQuery({
    queryKey: ["chat", chatId],
    queryFn: () => api<Detail>("/chats/" + chatId),
    enabled: !!chatId,
  });
  // Waiting for you: listed on Home, counted in the sidebar and on the app icon.
  const inbox = useQuery({
    queryKey: ["inbox"],
    queryFn: () => api<Inbox>("/inbox"),
    enabled: !!bootstrap.data,
    refetchInterval: () => (document.hidden ? false : 30000),
  });
  const waiting = inbox.data?.count ?? 0;
  // Home waits a moment for it, so a brief doesn't push the greeting aside.
  const brief = useQuery({
    queryKey: ["brief"],
    queryFn: () => api<Brief>("/brief"),
    enabled: !!bootstrap.data,
  });
  // Opening its chat (from a notification, say) counts as reading it.
  const edition = brief.data?.latest?.message;
  const unreadBrief =
    !!chatId &&
    edition?.chat_id === chatId &&
    edition.status === "complete" &&
    !edition.brief?.seen_at;
  useEffect(() => {
    if (!unreadBrief) return;
    void api("/brief/seen", {})
      .then(() => query.invalidateQueries({ queryKey: ["brief"] }))
      .catch(() => {});
  }, [unreadBrief, query]);
  const [patience, setPatience] = useState(true);
  useEffect(() => {
    if (!bootstrap.data) return;
    const timer = setTimeout(() => setPatience(false), 600);
    return () => clearTimeout(timer);
  }, [bootstrap.data]);
  const badged = bootstrap.data?.settings["push.badge"] !== false;
  useEffect(() => {
    if (!inbox.data) return;
    const icon = navigator as Navigator & {
      setAppBadge?: (count: number) => Promise<void>;
      clearAppBadge?: () => Promise<void>;
    };
    // Only installed apps with notifications allowed show it; elsewhere this does nothing.
    const work =
      badged && waiting > 0
        ? icon.setAppBadge?.(waiting)
        : icon.clearAppBadge?.();
    void work?.catch(() => {});
  }, [inbox.data, waiting, badged]);
  // Opening a notes chat (from Home, the sidebar or a notification) counts as reading them.
  const unreadNotes = inbox.data?.items.find(
    (item) => item.kind === "notes" && !!chatId && item.chat_id === chatId,
  )?.id;
  useEffect(() => {
    if (!unreadNotes) return;
    void api(`/notes/${unreadNotes}/seen`, {})
      .then(() => query.invalidateQueries({ queryKey: ["inbox"] }))
      .catch(() => {});
  }, [unreadNotes, query]);
  // And so does opening the chat of a watch that has told something.
  const unreadWatch = inbox.data?.items.find(
    (item) => item.kind === "watch" && !!chatId && item.chat_id === chatId,
  );
  const unreadTold =
    unreadWatch && `${unreadWatch.id}/${unreadWatch.message_id}`;
  useEffect(() => {
    if (!unreadTold) return;
    void api(`/watches/${unreadTold.split("/")[0]}/seen`, {})
      .then(() => {
        void query.invalidateQueries({ queryKey: ["inbox"] });
        void query.invalidateQueries({ queryKey: ["routines"] });
      })
      .catch(() => {});
  }, [unreadTold, query]);
  useEffect(() => {
    if (!routeHash.startsWith("#m-") || !detail.data) return;
    const frame = requestAnimationFrame(() =>
      document
        .getElementById(routeHash.slice(1))
        ?.scrollIntoView({ block: "center", behavior: "instant" }),
    );
    return () => cancelAnimationFrame(frame);
  }, [routeHash, detail.data]);
  const entering = useAppEntrance(
    !!bootstrap.data &&
      (!bootstrap.data.connections.length || models.isSuccess) &&
      (!chatId || detail.isSuccess),
  );
  const history = useInfiniteQuery({
    queryKey: ["chats", debounced],
    initialPageParam: "",
    placeholderData: keepPreviousData,
    queryFn: ({ pageParam }) =>
      api<components["schemas"]["ChatList"]>(
        "/chats?q=" +
          encodeURIComponent(debounced) +
          (debounced.trim() ? "" : "&folder=none") +
          (pageParam ? "&cursor=" + encodeURIComponent(pageParam) : ""),
      ),
    getNextPageParam: (last) => last.next_cursor ?? undefined,
  });
  const historyItems = history.data?.pages.flatMap((page) => page.items) ?? [];
  const detect = useQuery({
    queryKey: ["detect"],
    queryFn: () =>
      api<components["schemas"]["Detection"][]>("/connections/detect", {}),
    enabled: bootstrap.data?.connections.length === 0,
  });
  const active = useQuery({
    queryKey: ["active"],
    queryFn: () => api<components["schemas"]["ActiveRun"][]>("/runs/active"),
  });
  const context = useQuery({
    queryKey: ["context", chatId, detail.data?.chat.current_leaf_id],
    queryFn: () =>
      api<components["schemas"]["ContextInfo"]>(
        "/chats/" + chatId + "/context",
      ),
    enabled: !!detail.data?.chat.model_id,
  });
  const runs = useRuns((s) => s.runs),
    chatRuns = Object.entries(runs).filter(([, r]) => r.chatId === chatId),
    runEntry = chatRuns.find(([, r]) => r.stage !== "done") ?? chatRuns.at(-1),
    running = Boolean(runEntry && runEntry[1].stage !== "done") || busy;
  const current: Model | undefined =
    models.data?.find(
      (m) =>
        m.connection_id ===
          (detail.data?.chat.connection_id ?? selected?.connection_id) &&
        m.model_id === (detail.data?.chat.model_id ?? selected?.model_id),
    ) ??
    (detail.data?.chat.connection_id && detail.data.chat.model_id
      ? {
          connection_id: detail.data.chat.connection_id,
          model_id: detail.data.chat.model_id,
          display_name:
            detail.data.messages
              .slice()
              .reverse()
              .find(
                (message) =>
                  message.model?.model_id === detail.data?.chat.model_id,
              )?.model?.display_name ?? detail.data.chat.model_id,
          loaded: null,
          params_defaults: {},
          chat_capable: true,
          hidden: false,
          embedding: false,
        }
      : selected
        ? { ...selected, loaded: null }
        : undefined);
  const retainedPreviewIds = useMemo(
    () => [
      ...(detail.data?.messages ?? []).flatMap(
        (m) => m.attachments?.map((a) => a.id) ?? [],
      ),
      ...(pending?.attachments?.map((a) => a.id) ?? []),
    ],
    [detail.data?.messages, pending],
  );
  const {
    setFiles,
    effectiveFiles,
    attachmentVersion,
    waitingForTranscript,
    uploads,
    local: attachmentLocal,
    releasePreview,
    cancelUpload,
    retryUpload,
    discardPasted,
    dragging,
    setDragging,
    dragDepth,
    audioExtensions,
    upload,
    pick,
  } = useUploads({ query, bootstrap, current, retainedPreviewIds });
  const allowFileDrop = !workspace && !ui.settings && !ui.panel && !ui.sidebar;
  const [dropTarget, setDropTarget] = useState(false);
  const [hasDragged, setHasDragged] = useState(false);
  useEffect(() => {
    dragDepth.current = 0;
    setDragging(false);
    setDropTarget(false);
  }, [pathname, allowFileDrop, dragDepth, setDragging]);
  useEffect(() => {
    if (!dragging) return;
    const cancel = (event: KeyboardEvent | Event) => {
      if (event instanceof KeyboardEvent && event.key !== "Escape") return;
      if (event instanceof KeyboardEvent) {
        event.preventDefault();
        event.stopPropagation();
      }
      dragDepth.current = 0;
      setDragging(false);
      setDropTarget(false);
    };
    window.addEventListener("keydown", cancel, true);
    window.addEventListener("blur", cancel);
    return () => {
      window.removeEventListener("keydown", cancel, true);
      window.removeEventListener("blur", cancel);
    };
  }, [dragging, dragDepth, setDragging]);
  useEffect(() => {
    if (models.data?.length) void loadMarkdown().catch(() => {});
  }, [models.data]);
  useEffect(() => {
    const timer = setTimeout(() => setDebounced(search), 200);
    return () => clearTimeout(timer);
  }, [search]);
  useEffect(() => {
    if (models.data?.length && !selected) {
      setSelected(
        models.data.find(
          (m) =>
            m.model_id === bootstrap.data?.settings["default_model_id"] &&
            m.connection_id ===
              bootstrap.data?.settings["default_connection_id"],
        ) ?? models.data[0],
      );
      setWeb(Boolean(bootstrap.data?.settings["web.default_on"]));
      setLibrary(false);
      setLibraryScope(null);
    }
  }, [models.data, selected, bootstrap.data]);
  useEffect(() => {
    if (previousChat.current !== chatId && !chatId) {
      const choice = models.data?.find(
        (model) =>
          model.model_id === bootstrap.data?.settings.default_model_id &&
          model.connection_id ===
            bootstrap.data?.settings.default_connection_id,
      );
      if (choice) setSelected(choice);
      setDraftOverridden(false);
      setDraftParams({});
      setDraftPrompt(null);
      setLibrary(false);
      setLibraryScope(null);
      setWeb(Boolean(bootstrap.data?.settings["web.default_on"]));
    }
    previousChat.current = chatId;
  }, [chatId, models.data, bootstrap.data]);
  useEffect(() => {
    if (!detail.data) return;
    for (const run of active.data ?? []) {
      if (run.chat_id === chatId) {
        const snapshot = detail.data.messages.find(
          (m) => m.id === run.assistant_message_id,
        );
        if (snapshot) attachRun(run.run_id, run.chat_id, snapshot, query);
      }
    }
  }, [active.data, detail.data, chatId, query]);
  useShortcuts({ navigate, ui, desktop });
  const refresh = () => {
    void query.invalidateQueries({ queryKey: ["chat", chatId] });
    void query.invalidateQueries({ queryKey: ["chats"] });
    void query.invalidateQueries({ queryKey: ["folders"] });
    void query.invalidateQueries({ queryKey: ["folder-chats"] });
    void query.invalidateQueries({ queryKey: ["project"] });
    void query.invalidateQueries({ queryKey: ["bootstrap"] });
    void query.invalidateQueries({ queryKey: ["models"] });
  };
  const mutate = async (url: string, body: unknown, method?: string) => {
    try {
      await api(url, body, method);
      refresh();
      return true;
    } catch (e) {
      toast.error(failureCopy(e), { description: failureDetail(e) });
      return false;
    }
  };
  const { onSend, regenerate, stop } = useSend({
    query,
    navigate,
    chatId,
    owner,
    current,
    running,
    modelOperation,
    waitingForTranscript,
    detail,
    web,
    library: detail.data?.chat.library_enabled ?? library,
    libraryScope: chatId
      ? (detail.data?.chat.library_scope ?? null)
      : libraryScope,
    draftParams: effectiveDraftParams,
    draftPrompt: effectiveDraftPrompt,
    draftOverridden,
    effectiveFiles,
    setFiles,
    bootstrap,
    runEntry,
    refresh,
    ...sendState,
  });
  const readAhead = useReadAhead({
    chatId,
    owner,
    current,
    running,
    library: detail.data?.chat.library_enabled ?? library,
    web,
    draftOverridden,
    draftPrompt: effectiveDraftPrompt,
  });
  // Talking with the model (lib/talk): what's said goes through this message box's chat.
  const talking = useTalk((state) => state.phase !== "off");
  // Once there was one, its views stay for their way out.
  const [talkSeen, setTalkSeen] = useState(false);
  if (talking && !talkSeen) setTalkSeen(true);
  const voices = useSpeech((state) => state.voices);
  const mayTalk =
    !!current && !!voices && talk.can(!!bootstrap.data?.features.transcription);
  useEffect(() => {
    // Its code is there before the first tap.
    if (mayTalk) void talkCode().catch(() => {});
  }, [mayTalk]);
  useAtHand(mayTalk);
  useLayoutEffect(() => {
    talk.open({
      chat: chatId,
      free: !running && !loadingModel && !!current,
      send: async (text, run, heard) => {
        const aloud = { heard, run };
        const sent = await onSend(text, undefined, undefined, undefined, aloud);
        return sent ? sent.assistant_message.chat_id : null;
      },
      ahead: async () => {
        // Reading loads the model as well. Where there's nothing to read, that's done here.
        if (!(await readAhead(true)) && current?.loaded === false)
          await api("/models/load", {
            connection_id: current.connection_id,
            model_id: current.model_id,
          }).catch(() => {});
      },
    });
  });
  // It belongs to its chat: opening another one ends it.
  useEffect(() => {
    const { phase, chat } = useTalk.getState();
    if (phase !== "off" && !talk.arriving && chat !== chatId) talk.stop();
  }, [chatId]);
  useEffect(
    () => () => {
      talk.stop();
      talk.open(null);
    },
    [],
  );
  const chatProject = projectList.data?.find(
    (one) => one.id === detail.data?.chat.folder_id,
  );
  const chatParams = detail.data?.chat.params ?? effectiveDraftParams;
  const thinkValue = chatParams.reasoning as string | undefined;
  const setThinking = (reasoning: string | null) => {
    const params = { ...chatParams, reasoning };
    if (chatId) void mutate("/chats/" + chatId, { params }, "PATCH");
    else {
      setDraftOverridden(true);
      setDraftParams(params);
    }
  };
  const imageStatus = useQuery({
    queryKey: ["image-status"],
    queryFn: () => api<components["schemas"]["ImageStatus"]>("/images/status"),
  });
  const [imageCommand, setImageCommand] = useState<{
    chat?: string;
    command: ImageComposerCommand;
  }>();
  const [photoLoaded, setPhotoLoaded] = useState(false);
  const [pictureMode, setPictureMode] = useState(false);
  const [photo, setPhoto] = useState<PhotoEditor>();
  const [photoCommand, setPhotoCommand] = useState<PhotoCommand>();
  const choosePhoto = (source: PhotoCommand["source"]) => {
    setPhotoLoaded(true);
    setPhotoCommand({
      key: crypto.randomUUID(),
      owner,
      source,
    });
  };
  const iterationChat = useRef(chatId);
  iterationChat.current = chatId;
  // A new version waits until these are done (lib/pwa.ts). A recording comes back by itself.
  const busyFiles =
    uploads.length > 0 || effectiveFiles.some((file) => file.kind !== "audio");
  useEffect(() => {
    markUnfinished("files", busyFiles || !!photo);
    markUnfinished("browser", ui.browser);
    return () => {
      markUnfinished("files", false);
      markUnfinished("browser", false);
    };
  }, [busyFiles, photo, ui.browser]);
  const chatImages = useChatImages({
    chatId,
    owner,
    query,
    navigate,
    current,
    blocked: running || !!loadingModel,
    messages: detail.data?.messages ?? [],
    enabled: !workspace,
  });
  const iterateImage: ImageIteration = (job, action, position) => {
    if (action === "edit") {
      choosePhoto(job);
      return;
    }
    if (action === "more") {
      void chatImages.send(job.prompt, 1, undefined, job.id);
      return;
    }
    if (action === "refine") {
      setImageCommand({
        chat: chatId,
        command: {
          key: crypto.randomUUID(),
          mode: "image",
          refinement: { job, position },
        },
      });
      return;
    }
    if (current?.vision !== true) return;
    const origin = chatId;
    void (async () => {
      try {
        const response = await fetch(`/api/images/jobs/${job.id}/output/png`);
        if (!response.ok) throw new Error("Couldn't open this image.");
        const blob = await response.blob();
        if (iterationChat.current !== origin) return;
        setImageCommand({
          chat: origin,
          command: { key: crypto.randomUUID(), mode: "chat" },
        });
        await upload([
          new File([blob], `Aether-image-${job.id.slice(0, 8)}.png`, {
            type: "image/png",
          }),
        ]);
      } catch {
        toast.error("Couldn't attach this image. Try again.");
      }
    })();
  };
  /** Into the message box. A new chat's takes a moment to be there. */
  const writeNow = () => {
    const focus = (tries: number) => {
      const field =
        document.querySelector<HTMLTextAreaElement>(".composer textarea");
      field?.focus();
      if (tries && (!field || document.activeElement !== field))
        requestAnimationFrame(() => focus(tries - 1));
    };
    requestAnimationFrame(() => focus(30));
  };
  // "Ask" in the reader: the open file goes into this chat's message box, or into a new
  // chat's from Files. One that's in the chat already only needs the question.
  const asked = useRef<(file: AskedFile) => void>(() => {});
  asked.current = ({ ref, name }) => {
    if (workspace) void navigate("/");
    const said = workspace
      ? []
      : visiblePath(
          detail.data?.messages ?? [],
          detail.data?.chat.current_leaf_id ?? null,
        );
    const here = [
      ...effectiveFiles,
      ...said.flatMap((message) => message.attachments ?? []),
    ].some(
      (file) => file.origin === ref || fileRef.attachment(file.id) === ref,
    );
    if (!here) pick(ref, name);
    writeNow();
  };
  useEffect(() => onAskAboutFile((file) => asked.current(file)), []);
  // "Ask" in a recording: the same, by name; the model reads it when it's asked.
  const askedAbout = useRef<(recording: AskedRecording) => void>(() => {});
  askedAbout.current = (recording) => {
    if (workspace) void navigate("/");
    if (!askedRecordings.add(owner, recording))
      toast.error("A message can ask about five recordings.");
    writeNow();
  };
  useEffect(() => onAskAboutRecording((one) => askedAbout.current(one)), []);
  const saveParams = async (prompt: string | null, params: Params) => {
    if (chatId)
      return mutate(
        "/chats/" + chatId,
        { system_prompt: prompt, params },
        "PATCH",
      );
    else {
      setDraftOverridden(true);
      setDraftParams(params);
      setDraftPrompt(prompt);
      return true;
    }
  };
  const webBlocked =
    bootstrap.data?.settings["transcription.block_web"] !== false &&
    (effectiveFiles.some((file) => file.kind === "audio") ||
      uploads.some((upload) => !upload.failed && upload.kind === "audio") ||
      visiblePath(
        detail.data?.messages ?? [],
        detail.data?.chat.current_leaf_id ?? null,
      ).some((message) =>
        message.attachments?.some((file) => file.kind === "audio"),
      ));
  const effectiveLibrary = detail.data?.chat.library_enabled ?? library;
  const scope = chatId
    ? (detail.data?.chat.library_scope ?? null)
    : libraryScope;
  const libraryReason = (() => {
    if (!libraryIndex.data?.embedding)
      return "Choose an embedding model in Settings › Library";
    if (!libraryIndex.data.available) return "Library is unavailable";
    if (
      !libraryIndex.data.documents.some(
        (d) =>
          d.status === "ready" &&
          (!scope ||
            (d.collection_id &&
              scope.collection_ids?.includes(d.collection_id))),
      )
    )
      return "No ready files in this scope";
    if (libraryIndex.data.requires_local) {
      const connection = bootstrap.data?.connections.find(
        (c) => c.id === current?.connection_id,
      );
      const host = connection ? new URL(connection.base_url).hostname : "";
      if (!(host === "localhost" || host === "[::1]" || /^127\./.test(host)))
        return "Library text can only go to a local model";
    }
  })();
  const [composerNote, setComposerNote] = useState<{ text: string } | null>(
    null,
  );
  useEffect(() => {
    if (!composerNote) return;
    const timer = setTimeout(() => setComposerNote(null), 4000);
    return () => clearTimeout(timer);
  }, [composerNote]);
  const toggleLibrary = (value: boolean) => {
    if (value && libraryReason) return;
    setLibrary(value);
    if (value) {
      setWeb(false);
      setComposerNote({
        text: "Search is off while Library is on. They work one at a time.",
      });
    }
    if (chatId)
      void mutate("/chats/" + chatId, { library_enabled: value }, "PATCH");
  };
  const toggleWeb = (value: boolean) => {
    setWeb(value);
    if (value) {
      setLibrary(false);
      if (effectiveLibrary)
        setComposerNote({
          text: "Library is off while Search is on. They work one at a time.",
        });
    }
    if (chatId)
      void mutate("/chats/" + chatId, { web_enabled: value }, "PATCH");
  };
  // A new scheduled task starts from the last thing asked in the open chat.
  const routineUI = useRoutines(
    (chat) =>
      chat.id === chatId
        ? ([...visible].reverse().find((m) => m.role === "user")?.content ?? "")
        : "",
    pathname,
  );
  const composer = (
    <>
      {photoLoaded && (
        <Suspense fallback={null}>
          <PhotoEditingHost
            owner={owner}
            model={current}
            command={photoCommand}
            onChange={setPhoto}
            onApplied={(key) =>
              setPhotoCommand((old) => (old?.key === key ? undefined : old))
            }
          />
        </Suspense>
      )}
      <Composer
        key={owner}
        draftKey={owner}
        placeholder={
          projectId && project.data
            ? `New chat in ${project.data.name}…`
            : undefined
        }
        project={project.data ?? chatProject}
        images
        imageStatus={imageStatus.data}
        imageBusy={chatImages.busy}
        photoEdit={photo?.key === owner ? photo : undefined}
        onPhotoFile={choosePhoto}
        initialImageMode={
          Boolean(routeState?.imageMode) ||
          new URLSearchParams(routeSearch).has("image")
        }
        onImageSend={chatImages.send}
        followupJob={followupImage(
          visiblePath(
            chatImages.messages,
            detail.data?.chat.current_leaf_id ?? null,
          ),
        )}
        onImageCommandApplied={(key) =>
          setImageCommand((saved) =>
            saved?.command.key === key ? undefined : saved,
          )
        }
        imageCommand={
          imageCommand && imageCommand.chat === chatId
            ? imageCommand.command
            : undefined
        }
        optimistic={Boolean(chatId)}
        suggestions={!chatId && !projectId}
        audioExtensions={audioExtensions}
        attachmentExtensions={bootstrap.data?.attachment_extensions}
        model={current}
        onPictureModeChange={setPictureMode}
        disabled={!current || busy || chatImages.busy || !!loadingModel}
        running={running}
        onStop={stop}
        onBegin={() => void readAhead()}
        tools
        // While they talk, something typed is answered aloud too.
        onSend={async (text, tool) =>
          (!tool && talk.write(text)) || !!(await onSend(text, undefined, tool))
        }
        talking={talking}
        onTalk={mayTalk ? () => void talk.start(phone) : undefined}
        error={chatImages.error || sendError}
        files={effectiveFiles}
        attachmentLocal={attachmentLocal}
        onPreviewLoaded={releasePreview}
        onRetryUpload={retryUpload}
        visionModels={models.data}
        onChooseModel={(model) => void changeModel(model)}
        attachmentVersion={attachmentVersion}
        uploads={uploads}
        transcriptionReady={Boolean(bootstrap.data?.features.transcription)}
        webBlocked={webBlocked}
        webDefault={Boolean(bootstrap.data?.settings["web.default_on"])}
        watchBlocked={
          chatId && (routineUI.byChat.get(chatId)?.kind ?? "watch") !== "watch"
            ? "This chat has a scheduled task"
            : undefined
        }
        libraryControl={
          bootstrap.data?.features.library
            ? {
                enabled: effectiveLibrary,
                reason: libraryReason,
                scope,
                collections: libraryIndex.data?.collections ?? [],
                onToggle: toggleLibrary,
                onScope: (next) => {
                  setLibraryScope(next);
                  if (chatId)
                    void mutate(
                      "/chats/" + chatId,
                      { library_scope: next },
                      "PATCH",
                    );
                },
              }
            : undefined
        }
        onCancelUpload={cancelUpload}
        onAttach={upload}
        onPick={pick}
        onDiscardPasted={discardPasted}
        onRemove={(id) => {
          const remove = () => {
            setFiles((files) => files.filter((file) => file.id !== id));
            releasePreview(id);
            detachTranscription(id);
            useTranscripts.getState().remove(id);
          };
          if (
            effectiveFiles.find((file) => file.id === id)?.kind === "audio" ||
            effectiveFiles.find((file) => file.id === id)?.document
          )
            void api(`/attachments/${id}`, undefined, "DELETE").then(
              remove,
              (error) =>
                toast.error(failureCopy(error), {
                  description: failureDetail(error),
                }),
            );
          else remove();
        }}
        context={
          current
            ? {
                used_tokens:
                  (context.data?.used_tokens ?? 0) +
                  effectiveFiles.reduce(
                    (total, a) =>
                      total +
                      (a.kind === "image"
                        ? 800
                        : a.kind === "audio"
                          ? (a.transcript?.token_estimate ?? 0)
                          : (a.document?.token_estimate ??
                            Math.round(a.bytes * 0.3))),
                    0,
                  ),
                context_length: current.context_length ?? 8192,
                reserve:
                  typeof chatParams.max_tokens === "number"
                    ? chatParams.max_tokens
                    : typeof current.params_defaults?.max_tokens === "number"
                      ? current.params_defaults.max_tokens
                      : undefined,
              }
            : undefined
        }
        thinkValue={thinkValue}
        picker={
          <ModelPicker
            state={
              models.isLoading || bootstrap.isLoading ? "loading" : "ready"
            }
            models={models.data ?? []}
            connections={bootstrap.data?.connections}
            current={current}
            onChoose={(model) => void changeModel(model)}
            loadingModel={loadingModel}
            onModelAction={(model) =>
              model.loaded ? operateModel(model, true) : changeModel(model)
            }
            thinkValue={thinkValue}
            onThinkChange={setThinking}
          />
        }
        phone={phone}
        onNewChat={() => navigate("/")}
        onRoom={async (context_length) => {
          if (
            current &&
            (await mutate(
              "/models/prefs",
              {
                connection_id: current.connection_id,
                model_id: current.model_id,
                context_length,
              },
              "PUT",
            ))
          )
            toast(
              `${modelLabel(current)} can hold ${sizeLabel(context_length)} now`,
            );
        }}
        web={detail.data?.chat.web_enabled ?? web}
        onWebChange={
          bootstrap.data?.features.web_search ? toggleWeb : undefined
        }
      />
      {composerNote && (
        <p className="composer-note" role="status">
          {composerNote.text}
        </p>
      )}
    </>
  );
  // At the foot of a phone's screen the player stands over the message box.
  const talkBar = (floating = false) =>
    talking || talkSeen ? (
      <Suspense fallback={null}>
        <TalkBar floating={floating} />
      </Suspense>
    ) : null;
  const boxed = (
    <>
      {phone && <SpeechBar />}
      {talkBar()}
      {composer}
    </>
  );
  const panel =
    chatId && !detail.data ? (
      <ChatControlsUnavailable
        drawer={phone && !wide}
        failed={detail.isError}
        retry={() => void detail.refetch()}
      />
    ) : (
      <LiveChatSettings
        imageOnly={pictureMode}
        drawer={phone && !wide}
        key={`${owner}:${current?.connection_id}:${current?.model_id}:${defaultPreset?.id}`}
        chat={detail.data?.chat}
        initialPreset={
          !chatId && !draftOverridden ? defaultPreset?.id : undefined
        }
        draftParams={effectiveDraftParams}
        draftPrompt={effectiveDraftPrompt}
        model={current}
        onSave={saveParams}
        onDefaults={(params) => {
          if (current)
            return mutate(
              "/models/prefs",
              {
                connection_id: current.connection_id,
                model_id: current.model_id,
                params,
              },
              "PUT",
            );
        }}
        onContext={(length) => {
          if (current)
            return mutate(
              "/models/prefs",
              {
                connection_id: current.connection_id,
                model_id: current.model_id,
                context_length: length,
              },
              "PUT",
            );
        }}
      />
    );
  const controlDraftKey = controlsKey(
    chatId,
    current?.connection_id,
    current?.model_id,
  );
  const controlsStuck = useControlDrafts(
    (s) => !!s.drafts[controlDraftKey]?.stuck,
  );
  // The schedule sheet's code comes when it's first opened, and stays for its way out.
  const scheduling = useScheduling((state) => state.key > 0);
  // "every weekday at 7, brief me…" or "remind me tomorrow…" in the last message: offer to
  // put it on a schedule.
  const [dismissedOffers, setDismissedOffers] = useState<string[]>(() => {
    try {
      return JSON.parse(
        localStorage.getItem("routine-offers-dismissed") ?? "[]",
      );
    } catch {
      return [];
    }
  });
  const dismissOffer = (id: string) =>
    setDismissedOffers((current) => {
      const next = [...current.slice(-49), id];
      try {
        localStorage.setItem("routine-offers-dismissed", JSON.stringify(next));
      } catch {
        /* Storage may be unavailable; the offer just comes back next time. */
      }
      return next;
    });
  const browserOn = bootstrap.data?.settings["browser.enabled"] === true;
  // On a computer the sidebar folds to a strip that has its own button.
  const openSidebar = !desktop && (
    <IconButton label="Open sidebar" onClick={() => ui.set({ sidebar: true })}>
      <MenuLines />
    </IconButton>
  );
  // What a computer has as buttons in the top bar.
  const chatItems = (
    <>
      <DropdownMenuItem onSelect={() => ui.set({ panel: true })}>
        <SlidersHorizontal />
        Chat controls
        {controlsStuck && (
          <span className="ml-auto text-xs text-fg-3">Not saved</span>
        )}
      </DropdownMenuItem>
      {browserOn && (
        <DropdownMenuItem onSelect={() => ui.set({ browser: true })}>
          <AppWindow />
          Aether’s browser
        </DropdownMenuItem>
      )}
      <DropdownMenuSeparator />
    </>
  );
  // A project that was deleted: its page is gone, a chat of it goes on.
  const leaveProject = (gone: Folder) => {
    if (gone.id === projectId) navigate("/");
  };
  const menu = (chat: Chat, first?: ReactNode) => (
    <ChatMenu
      chat={chat}
      first={first}
      marked={!!first && controlsStuck}
      ui={ui}
      mutate={mutate}
      setAction={setAction}
      projects={projectList.data}
      routine={routineUI.byChat.get(chat.id)?.kind}
      onRoutine={() => routineUI.edit(chat)}
    />
  );
  const activeChats = Object.values(runs)
    .filter((run) => run.stage !== "done")
    .map((run) => run.chatId);
  const list = (over = false) => (
    <HistoryList
      over={over}
      search={search}
      settled={search === debounced && !history.isPlaceholderData}
      setSearch={setSearch}
      history={history}
      historyItems={
        search ? historyItems : historyItems.filter((chat) => !chat.folder_id)
      }
      projects={
        <ProjectsGroup
          projects={projectList.data ?? []}
          loading={projectList.isPending}
          failed={projectList.isError}
          retry={() => void projectList.refetch()}
          menu={menu}
          over={over}
          projectId={projectId && !workspace ? projectId : undefined}
          chat={detail.data?.chat}
          onOpen={() => ui.set({ sidebar: false })}
          onDeleted={leaveProject}
        />
      }
      chatId={chatId}
      menu={menu}
      ui={ui}
      activeChats={activeChats}
      routineChats={routineUI.chatIds}
      watchChats={routineUI.watching}
    />
  );
  let visible = visiblePath(
    chatImages.messages,
    detail.data?.chat.current_leaf_id ?? null,
  );
  if (runEntry) {
    const live = runEntry[1].message;
    visible = visible.map((m) => (m.id === live.id ? live : m));
    if (!visible.some((m) => m.id === live.id)) visible.push(live);
  }
  const lastUser = [...visible].reverse().find((m) => m.role === "user");
  // Notes on a recording, and changes to a file, are done once: "Priya starts on weekdays".
  const answer = visible.at(-1);
  const once =
    answer?.document?.notes ||
    answer?.agent?.steps?.some((step) => step.kind === "edit");
  const parsedOffer =
    chatId && lastUser && !running && !once && !routineUI.byChat.has(chatId)
      ? askedForLater(lastUser.content)
      : null;
  const routineOffer =
    parsedOffer && lastUser && !dismissedOffers.includes(lastUser.id)
      ? { ...parsedOffer, id: lastUser.id }
      : null;
  // "Let me know when …", sent as a question.
  const watchOffer =
    chatId &&
    lastUser &&
    !running &&
    !routineOffer &&
    !lastUser.tool &&
    !lastUser.attachments?.length &&
    !routineUI.byChat.has(chatId) &&
    !dismissedOffers.includes(lastUser.id) &&
    asksToWatch(lastUser.content)
      ? lastUser
      : null;
  const runId = runEntry?.[1].message.id;
  const all = useMemo(() => {
    const rows = [...(detail.data?.messages ?? [])];
    if (runId && !rows.some((m) => m.id === runId))
      rows.push({
        id: runId,
        chat_id: chatId!,
        role: "assistant",
        content: "",
        status: "streaming",
        created_at: "",
      });
    return rows;
  }, [detail.data?.messages, runId, chatId]);
  return (
    <WorkspaceContext.Provider
      value={{
        chatPath: chatId
          ? `/c/${chatId}`
          : projectId
            ? projectPath(projectId)
            : "/",
        waiting,
        modelKey: current
          ? `${current.connection_id}/${current.model_id}`
          : undefined,
      }}
    >
      <div
        className="app-shell"
        data-app-entry={entering || undefined}
        data-side-open={(ui.sidebar && !desktop) || undefined}
        data-behind={(ui.settings && phone) || undefined}
      >
        <aside className="sidebar-desktop" data-collapsed={ui.collapsed}>
          <Sidebar collapsed={ui.collapsed} history={list()} />
        </aside>
        <main
          className="app-main"
          data-file-drag={dragging || undefined}
          data-drop-target={dropTarget || undefined}
          onDragOver={(e) => {
            if (!allowFileDrop || !e.dataTransfer.types.includes("Files"))
              return;
            e.preventDefault();
            e.dataTransfer.dropEffect = "copy";
            setDropTarget(
              dragging && !!(e.target as Element).closest?.(".composer"),
            );
          }}
          onDragEnter={(e) => {
            if (allowFileDrop && e.dataTransfer.types.includes("Files")) {
              e.preventDefault();
              dragDepth.current++;
              setHasDragged(true);
              setDragging(true);
            }
          }}
          onDragLeave={() => {
            if (--dragDepth.current <= 0) {
              dragDepth.current = 0;
              setDragging(false);
              setDropTarget(false);
            }
          }}
          onDrop={(e) => {
            if (!allowFileDrop || !e.dataTransfer.types.includes("Files"))
              return;
            e.preventDefault();
            dragDepth.current = 0;
            setDragging(false);
            setDropTarget(false);
            const dropped = Array.from(e.dataTransfer.files);
            // On a project's page: with this message, or for all its chats.
            if (
              projectId &&
              project.data &&
              !(e.target as Element).closest?.(".composer")
            )
              projectFiles.upload(dropped);
            else upload(dropped);
          }}
        >
          {hasDragged && (
            <Suspense fallback={null}>
              <DropOverlay
                active={dragging}
                project={dropTarget ? undefined : project.data?.name}
              />
            </Suspense>
          )}
          {workspace ? (
            <header className="topbar">
              {openSidebar}
              {/* These pages carry their own large title. */}
              <span className="topbar-title" />
            </header>
          ) : (
            <header
              data-scrolled={scrolled || titleAway || undefined}
              className="topbar"
            >
              {openSidebar}
              {detail.data && chatProject && (
                <Link
                  to={projectPath(chatProject.id)}
                  className={phone ? "icon-button topbar-project" : "crumb"}
                  aria-label={`Project ${chatProject.name}`}
                >
                  <ProjectIcon look={chatProject} />
                  {!phone && <span>{chatProject.name}</span>}
                </Link>
              )}
              {detail.data ? (
                <ChatTitle
                  key={detail.data.chat.id}
                  title={detail.data.chat.title}
                  onRename={(title) =>
                    mutate("/chats/" + detail.data!.chat.id, { title }, "PATCH")
                  }
                />
              ) : (
                // A project's name comes up here once it has scrolled away.
                <span
                  className="topbar-title"
                  data-away={projectId ? titleAway : undefined}
                  aria-hidden={projectId ? true : undefined}
                >
                  {projectId ? project.data?.name : ""}
                </span>
              )}
              {routineUI.chip(detail.data?.chat.id)}
              {phone && projectId && project.data ? (
                <ProjectMenu
                  project={project.data}
                  first={chatItems}
                  onDeleted={() => navigate("/")}
                />
              ) : phone && detail.data ? (
                <>
                  {/* A phone has room for two buttons beside the title: the rest is in the
                      chat's own menu. */}
                  <IconButton label="New chat" asChild>
                    <Link to="/">
                      <SquarePen />
                    </Link>
                  </IconButton>
                  {menu(detail.data.chat, chatItems)}
                </>
              ) : (
                <>
                  {browserOn && (
                    <IconButton
                      label="Aether's browser"
                      aria-pressed={ui.browser}
                      onClick={() => ui.set({ browser: !ui.browser })}
                    >
                      <AppWindow />
                    </IconButton>
                  )}
                  <IconButton
                    label="Chat controls"
                    className="relative"
                    onClick={() => ui.set({ panel: !ui.panel })}
                  >
                    <SlidersHorizontal />
                    {controlsStuck && (
                      <span
                        aria-hidden="true"
                        className="absolute right-1 top-1 size-1.5 rounded-full bg-brand"
                      />
                    )}
                    {controlsStuck && (
                      <span className="sr-only">Not saved</span>
                    )}
                  </IconButton>
                  {detail.data && menu(detail.data.chat)}
                </>
              )}
            </header>
          )}
          {workspace ? (
            <Outlet />
          ) : bootstrap.isError ? (
            <OfflineNotice
              detail={String(bootstrap.error)}
              onRetry={() => void bootstrap.refetch()}
            />
          ) : bootstrap.data?.connections.length === 0 ? (
            <Welcome
              detections={detect.data}
              error={detect.isError}
              onAdd={(base_url) =>
                void mutate("/connections", { kind: "ollama", base_url })
              }
              onRetry={() => void detect.refetch()}
              onSettings={() =>
                ui.set({
                  settings: true,
                  settingsPane: "Connections",
                  sidebar: false,
                })
              }
            />
          ) : projectId ? (
            <ProjectPage
              key={projectId}
              id={projectId}
              composer={boxed}
              docked={phone}
              menu={menu}
              activeChats={activeChats}
              onHome={() => navigate("/")}
              onTitleAway={setTitleAway}
            />
          ) : !chatId ? (
            <EmptyState
              composer={boxed}
              feed={<HomeFeed />}
              docked={phone}
              settled={!patience || brief.isFetched}
            />
          ) : (
            <RoutineRuns.Provider value={routineUI.runIds}>
              <ChatProject.Provider value={chatProject}>
                <LiveThread
                  onStop={stop}
                  onAnswerNow={() => {
                    if (runEntry && runEntry[1].stage !== "done")
                      void api(`/runs/${runEntry[0]}/answer-now`, {}).catch(
                        () => toast.error("Couldn’t skip ahead. Try again."),
                      );
                  }}
                  onPlan={async (change) => {
                    if (!runEntry) return false;
                    try {
                      await api(`/runs/${runEntry[0]}/plan`, change);
                      return true;
                    } catch (e) {
                      toast.error(failureCopy(e), {
                        description: failureDetail(e),
                      });
                      return false;
                    }
                  }}
                  attachmentLocal={attachmentLocal}
                  onImageIteration={iterateImage}
                  onImageAction={(message, action) =>
                    void chatImages.action(message, action)
                  }
                  pending={pending?.chat_id === chatId ? pending : null}
                  position={runEntry?.[1].position}
                  onScrollChange={setScrolled}
                  selectedModel={current}
                  messages={visible}
                  all={all}
                  stage={runEntry?.[1].stage}
                  steps={runEntry?.[1].steps}
                  scrollRef={scroll}
                  endRef={toEnd}
                  onAboveBottomChange={setAbove}
                  onRegenerate={(m, force) =>
                    m.watch
                      ? routineUI.look(m.chat_id)
                      : void regenerate(m, force)
                  }
                  onRegenerateWith={(m, model) =>
                    void regenerate(m, false, model)
                  }
                  models={models.data ?? []}
                  connections={bootstrap.data?.connections ?? []}
                  onSettings={(pane) =>
                    ui.set({
                      settings: true,
                      ...(pane ? { settingsPane: pane } : {}),
                    })
                  }
                  onChatSettings={() => ui.set({ panel: true })}
                  onNew={() => navigate("/")}
                  onContinue={(message) =>
                    void onSend("Continue your previous answer.", message.id)
                  }
                  continueBlocked={
                    running ||
                    chatImages.busy ||
                    !!loadingModel ||
                    effectiveFiles.length > 0 ||
                    uploads.length > 0
                  }
                  onEdit={async (m, text) =>
                    !!(await onSend(
                      text,
                      m.parent_id ?? null,
                      m.tool ?? undefined,
                      { recordings: m.recordings },
                    ))
                  }
                  onBranch={(id) =>
                    void mutate(
                      "/chats/" + chatId,
                      { current_leaf_id: latestLeaf(all, id) },
                      "PATCH",
                    )
                  }
                  sources={{
                    ...detail.data?.sources,
                    ...(runEntry
                      ? {
                          [runEntry[1].message.id]:
                            runEntry[1].sources ??
                            detail.data?.sources?.[runEntry[1].message.id] ??
                            [],
                        }
                      : {}),
                  }}
                  reads={detail.data?.reads}
                />
              </ChatProject.Provider>
              <div className="composer-row relative" data-testid="composer-row">
                <Button
                  data-slot="scroll-bottom"
                  data-state={above ? "visible" : "hidden"}
                  inert={!above}
                  tabIndex={above ? 0 : -1}
                  aria-hidden={!above}
                  aria-label="Scroll to bottom"
                  className="to-bottom"
                  onClick={() => toEnd.current?.()}
                >
                  <ArrowDown />
                </Button>
                {routineOffer && detail.data && (
                  <RoutineOffer
                    schedule={routineOffer.schedule}
                    prompt={routineOffer.prompt}
                    onSetUp={() => {
                      openSchedule({
                        kind: "task",
                        chatId,
                        prompt: routineOffer.prompt,
                        when: routineOffer.schedule,
                        web:
                          !routineOffer.schedule.date &&
                          !detail.data!.chat.library_enabled,
                      });
                      dismissOffer(routineOffer.id);
                    }}
                    onDismiss={() => dismissOffer(routineOffer.id)}
                  />
                )}
                {watchOffer && (
                  <WatchOffer
                    onWatch={() =>
                      void onSend(watchOffer.content, undefined, "watch")
                    }
                    onDismiss={() => dismissOffer(watchOffer.id)}
                  />
                )}
                <SpeechBar />
                {talkBar()}
                {composer}
              </div>
            </RoutineRuns.Provider>
          )}
          {/* Pages without a message box at their foot: on a phone Home and a project have one. */}
          {(workspace || (!chatId && !phone)) && <SpeechBar floating />}
          {workspace && talkBar(true)}
        </main>
        {browserPanel && (desktop || aetherApp) && (
          <Suspense fallback={null}>
            <BrowserPanel closing={!ui.browser} />
          </Suspense>
        )}
        {readerPanel && (desktop || aetherApp) && (
          <Suspense fallback={null}>
            <ReaderPanel closing={!ui.reader} />
          </Suspense>
        )}
        <Panels
          ui={ui}
          wide={wide}
          phone={phone}
          panel={panel}
          list={list(true)}
          chat={!workspace}
        />
        <SettingsDialog
          searchEnabled={Boolean(bootstrap.data?.features.web_search)}
          values={{
            Models: current ? modelLabel(current) : undefined,
            Memory:
              bootstrap.data?.settings["memory.enabled"] === false
                ? "Off"
                : "On",
            Websites: browserOn ? "On" : "Off",
            Voice: voiceName,
          }}
          renderPane={(pane) => (
            <Suspense fallback={<Loading label="Loading settings…" />}>
              <LiveSettingsPane
                pane={pane}
                onClose={() => ui.set({ settings: false })}
                bootstrap={bootstrap.data}
                models={models.data ?? []}
                onModelAction={(model) =>
                  model.loaded ? operateModel(model, true) : changeModel(model)
                }
              />
            </Suspense>
          )}
        />
        {ui.browser && !desktop && !aetherApp && (
          <Suspense fallback={null}>
            <BrowserSheet />
          </Suspense>
        )}
        {ui.reader && !desktop && !aetherApp && (
          <Suspense fallback={null}>
            <ReaderSheet />
          </Suspense>
        )}
        {craftWindow && (
          <Suspense fallback={null}>
            <CraftWindow />
          </Suspense>
        )}
        <CommandPalette
          chatActionsDisabled={workspace}
          open={ui.command}
          onOpenChange={(command) => ui.set({ command })}
          onChat={(chat) => navigate("/c/" + chat.id)}
          projects={projectList.data}
          onProject={(one) => navigate(projectPath(one.id))}
          searchDisabled={webBlocked || !bootstrap.data?.features.web_search}
          libraryDisabled={!effectiveLibrary && !!libraryReason}
          actions={{
            newChat: () => navigate("/"),
            newProject: () => openProject({ kind: "new" }),
            images: () => navigate("/images"),
            files: () => navigate("/files"),
            meetings: () => navigate("/meetings"),
            scheduled: () => navigate("/scheduled"),
            switchModel: () =>
              window.dispatchEvent(new Event("workbench:choose-model")),
            toggleSearch: () => {
              if (webBlocked || !bootstrap.data?.features.web_search) return;
              const next = !(detail.data?.chat.web_enabled ?? web);
              toggleWeb(next);
            },
            toggleLibrary: () => toggleLibrary(!effectiveLibrary),
            chatSettings: () => ui.set({ panel: true }),
            applyPreset: () => ui.set({ panel: true, choosePreset: true }),
            settings: () => ui.set({ settings: true }),
            shortcuts: () =>
              ui.set({ settings: true, settingsPane: "Shortcuts" }),
            toggleTheme: () =>
              ui.set({
                theme:
                  resolvedTheme(
                    ui.theme,
                    matchMedia("(prefers-color-scheme: dark)").matches,
                  ) === "dark"
                    ? "light"
                    : "dark",
              }),
          }}
        />
        <ChatActionDialog
          action={action}
          onClose={() => setAction(null)}
          onApply={(title) => {
            if (action) {
              if (action.kind === "delete") {
                void mutate("/chats/" + action.chat.id, undefined, "DELETE");
                if (chatId === action.chat.id) navigate("/");
              } else
                void mutate("/chats/" + action.chat.id, { title }, "PATCH");
              setAction(null);
            }
          }}
        />
        {(talking || talkSeen) && (
          <Suspense fallback={null}>
            <TalkView />
          </Suspense>
        )}
        {scheduling && (
          <Suspense fallback={null}>
            <ScheduleHost />
          </Suspense>
        )}
        {projectSheet && (
          <Suspense fallback={null}>
            <ProjectSheets />
          </Suspense>
        )}
      </div>
    </WorkspaceContext.Provider>
  );
}
