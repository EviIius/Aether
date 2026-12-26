import { attachmentIssues } from "@/lib/attachment-issues";
import { thinkingGlow } from "@/lib/thinking";
import type { PhotoEditor, PhotoSubmission } from "@/hooks/usePhotoEdit";
import { AddMenu } from "./AddMenu";
import { ContextMeter } from "./ContextMeter";
import { Starters, STARTER_ICONS, type Starter } from "./Starters";
import { ToolChips } from "./ToolChips";
import { ToolMenu, type ToolEntry, type ToolMenuKeys } from "./ToolMenu";
import { fileAccept } from "@/lib/file-kinds";
import { useMediaQuery } from "@/hooks/useMediaQuery";
import { useTextDraft } from "@/hooks/useTextDraft";
import type { AttachmentLocal } from "@/hooks/useUploads";
import { contextBudget } from "@/lib/context-budget";
import { moreRoom } from "@/lib/context-sizes";
import { LibraryControl } from "./LibraryControl";
import {
  DictateButton,
  MeetingRecorder,
  UnfinishedRecordings,
} from "./Dictation";
import { canRecord } from "@/lib/dictation";
import {
  atWord,
  ledBy,
  TOOLS,
  toolDrafts,
  withoutAt,
  type AtWord,
  type MessageTool,
} from "@/lib/tools";
import { asksToWatch } from "@/lib/watches";
import { openSchedule } from "@/stores/scheduling";
import { forget as forgetRecording } from "@/lib/recording-store";
import { asked, useAskedRecordings, type AskedRecording } from "@/stores/asked";
import { useUI } from "@/stores/ui";
import { type AudioUpload } from "./AudioChip";
import {
  lazy,
  Suspense,
  useId,
  useRef,
  useState,
  useLayoutEffect,
  useEffect,
} from "react";
import { toast } from "sonner";
import {
  ArrowUp,
  AudioLines,
  CalendarClock,
  Eye,
  Plus,
  X,
  Square,
  ImageIcon,
  ImagePlus,
  MoreHorizontal,
  ChevronDown,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { IconButton } from "@/components/app/IconButton";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import {
  Tooltip,
  TooltipContent,
  TooltipTrigger,
} from "@/components/ui/tooltip";
import {
  imageDrafts,
  beginDraftSend,
  finishDraftSend,
  editDraft,
  imageRefinements,
  type ImageComposerCommand,
} from "@/lib/composer-drafts";
import { kindOf } from "@/components/files/kinds";
import { modelLabel } from "@/lib/chat-presentation";
import { validImageSeed } from "@/lib/image-seeds";
import type { ImageJob } from "@/lib/image-events";
import type { Folder } from "@/lib/projects";
const AttachmentTray = lazy(() =>
  import("./AttachmentTray").then((m) => ({ default: m.AttachmentTray })),
);
const PhotoReferenceTray = lazy(() => import("./PhotoReferenceTray"));
/** True while something is open, and for a moment after: time to fade away. */
function useLeaving(open: boolean, ms: number) {
  const [shown, setShown] = useState(open);
  useEffect(() => {
    if (open) {
      setShown(true);
      return;
    }
    const timer = setTimeout(() => setShown(false), ms);
    return () => clearTimeout(timer);
  }, [open, ms]);
  return open || shown;
}

/** The Home chip for notes: its words ask for notes in the template and a Word file. */
export const MEETING_NOTES =
  "Make detailed notes from the attached transcript, with flows, as a Word document.";

export function Composer({
  draftKey,
  images = false,
  previewImages = false,
  imageStatus,
  initialImageMode = false,
  imageBusy = false,
  onImageSend,
  imageCommand,
  onImageCommandApplied,
  starter = "",
  optimistic = false,
  running = false,
  autoFocus = false,
  onSend,
  model,
  disabled = false,
  onStop,
  onBegin,
  web = false,
  onWebChange,
  onAttach,
  onPick,
  files = [],
  attachmentVersion = 0,
  onRemove,
  context,
  thinkValue,
  error,
  suggestions = false,
  transcriptionReady = false,
  uploads = [],
  audioExtensions = [],
  attachmentExtensions,
  onCancelUpload,
  webBlocked = false,
  webDefault = false,
  watchBlocked,
  libraryControl,
  attachmentFixtures,
  attachmentLocal,
  onPreviewLoaded,
  onRetryUpload,
  visionModels,
  onChooseModel,
  onDiscardPasted,
  photoEdit,
  onPhotoFile,
  followupJob,
  onPictureModeChange,
  picker,
  phone = false,
  onNewChat,
  onRoom,
  tools = false,
  placeholder = "Message…",
  project,
  talking = false,
  onTalk,
}: {
  /** A conversation is going on: what's typed joins it. */
  talking?: boolean;
  /** Begins one. The Send button does that while the box is empty. */
  onTalk?: () => void;
  /** Offer tools by name for one message: with @, and in the + menu. */
  tools?: boolean;
  /** What stands in the empty box, where a message does something else. */
  placeholder?: string;
  /** The project it's in: its files come first in the @ menu. */
  project?: Pick<Folder, "id" | "name">;
  onPictureModeChange?: (value: boolean) => void;
  followupJob?: ImageJob;
  /** The model and thinking pill, beside the +. */
  picker?: React.ReactNode;
  /** Ways to start go above the message box (phones, where the box is at the bottom). */
  phone?: boolean;
  onNewChat?: () => void;
  /** Give the model a bigger context. */
  onRoom?: (tokens: number) => Promise<unknown>;
  photoEdit?: PhotoEditor;
  onPhotoFile?: (file: File) => void;
  attachmentFixtures?: React.ComponentProps<typeof AttachmentTray>["fixtures"];
  attachmentLocal?: Record<string, AttachmentLocal>;
  onPreviewLoaded?: (id: string) => void;
  onRetryUpload?: (id: string) => void;
  visionModels?: import("@/lib/api").Model[];
  onChooseModel?: (model: import("@/lib/api").Model) => void;
  onDiscardPasted?: (key: string) => void;
  draftKey?: string;
  images?: boolean;
  previewImages?: boolean;
  imageStatus?: import("@/lib/api-types").components["schemas"]["ImageStatus"];
  initialImageMode?: boolean;
  imageBusy?: boolean;
  imageCommand?: ImageComposerCommand;
  onImageCommandApplied?: (key: string) => void;
  onImageSend?: (
    prompt: string,
    count: number,
    seeds?: number[],
    sourceJob?: string,
    photo?: PhotoSubmission,
    followup?: ImageJob,
  ) => Promise<boolean>;
  optimistic?: boolean;
  libraryControl?: React.ComponentProps<typeof LibraryControl>;
  transcriptionReady?: boolean;
  audioExtensions?: string[];
  attachmentExtensions?: import("@/lib/api").Bootstrap["attachment_extensions"];
  uploads?: AudioUpload[];
  onCancelUpload?: (id: string) => void;
  webBlocked?: boolean;
  /** Whether new chats search by default; chips only show where a chat differs. */
  webDefault?: boolean;
  /** Why this chat can't watch for something. */
  watchBlocked?: string;
  starter?: string;
  suggestions?: boolean;
  running?: boolean;
  autoFocus?: boolean;
  onSend?: (text: string, tool?: MessageTool) => void | Promise<boolean | void>;
  error?: string;
  model?: import("@/lib/api").Model;
  disabled?: boolean;
  onStop?: () => void;
  /** Someone begins to write a message. */
  onBegin?: () => void;
  web?: boolean;
  onWebChange?: (value: boolean) => void;
  onAttach?: (
    files: File[],
    pasted?: { characters: number },
  ) => string[] | void;
  /** A file Aether has, picked by name: it's that file, not a copy of it. */
  onPick?: (ref: string, name: string) => void;
  files?: import("@/lib/api").Attachment[];
  attachmentVersion?: number;
  onRemove?: (id: string) => void;
  context?: { used_tokens: number; context_length: number; reserve?: number };
  thinkValue?: string;
}) {
  const [value, setValue] = useTextDraft(draftKey, starter);
  const [imageValue, setImageValue] = useState(() =>
    draftKey ? (imageDrafts.get(draftKey) ?? "") : "",
  );
  const [refinement, setRefinement] = useState(() =>
    draftKey ? imageRefinements.get(draftKey) : undefined,
  );
  const [imageMode, setImageMode] = useState(initialImageMode);
  const [createFresh, setCreateFresh] = useState(false);
  const editing = !!photoEdit?.draft.active;
  const followup =
    imageMode && !createFresh && !refinement ? followupJob : undefined;
  const pictureMode = imageMode || editing;
  useEffect(
    () => onPictureModeChange?.(pictureMode),
    [pictureMode, onPictureModeChange],
  );
  const photoInput = useRef<HTMLInputElement>(null);
  useLayoutEffect(() => {
    if (editing) setImageMode(false);
  }, [editing]);
  const previousAttachmentVersion = useRef(attachmentVersion);
  useEffect(() => {
    const incoming = attachmentVersion !== previousAttachmentVersion.current;
    previousAttachmentVersion.current = attachmentVersion;
    if (incoming) {
      setImageMode(false);
      photoEdit?.setActive(false);
    }
  }, [attachmentVersion]); // eslint-disable-line react-hooks/exhaustive-deps
  const [count, setCount] = useState(1);
  const [seeds, setSeeds] = useState(["", "", ""]);
  const imageAvailable = previewImages || Boolean(imageStatus?.available);
  const visibleValue = editing
    ? photoEdit.draft.text
    : imageMode
      ? imageValue
      : value;
  const validSeeds = seeds
    .slice(0, count)
    .every((seed) => !seed || validImageSeed(seed));
  const fixedSeeds = seeds.slice(0, count).some(Boolean);
  const completeSeeds = !fixedSeeds || seeds.slice(0, count).every(Boolean);
  useEffect(() => {
    if (draftKey) {
      imageDrafts.set(draftKey, imageValue);
    }
  }, [draftKey, value, imageValue]);
  // What this one message is sent with, picked by name.
  const [tool, setToolNow] = useState<MessageTool | undefined>(() =>
    tools && draftKey ? toolDrafts.get(draftKey) : undefined,
  );
  const setTool = (next: MessageTool | undefined) => {
    setToolNow(next);
    if (!draftKey) return;
    if (next) toolDrafts.set(draftKey, next);
    else toolDrafts.delete(draftKey);
  };
  const [toolsOpen, setToolsOpen] = useState(false);
  const toolsButton = useRef<HTMLButtonElement>(null);
  const coarse = useMediaQuery("(pointer: coarse)");
  const revision = useRef(0),
    mounted = useRef(true);
  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
    };
  }, []);
  const began = useRef(0);
  const updateDraft = (text: string) => {
    revision.current++;
    if (editing) {
      photoEdit.setText(text);
      return;
    }
    if (draftKey && !imageMode) editDraft(draftKey);
    if (!imageMode && text.startsWith("/image ") && imageAvailable) {
      setImageMode(true);
      setImageValue(text.slice(7));
      setValue("");
    } else if (imageMode) setImageValue(text);
    else {
      // From the first character, and again after a pause: the model may have been busy with
      // something else since.
      if (text && (!value || Date.now() - began.current > 300_000)) {
        began.current = Date.now();
        onBegin?.();
      }
      setValue(text);
    }
  };
  const toggleImage = () => {
    photoEdit?.setActive(false);
    setCreateFresh(false);
    setImageMode((mode) => !mode);
    requestAnimationFrame(() => textarea.current?.focus());
  };
  const fileInput = useRef<HTMLInputElement>(null);
  const [meeting, setMeeting] = useState(false);
  // "Record" on the Meetings page: this message box starts it.
  const recordNow = useUI((ui) => ui.record);
  const mayRecord = !!onAttach && !!transcriptionReady;
  useEffect(() => {
    if (!recordNow || !mayRecord) return;
    useUI.getState().set({ record: false });
    if (canRecord()) setMeeting(true);
  }, [recordNow, mayRecord]);
  // Thinking harder than the model normally does lights the composer's edge.
  const glow = pictureMode
    ? undefined
    : thinkingGlow(model?.reasoning, thinkValue);
  // Meeting recordings kept in this browser until their upload shows up as an attachment.
  const [kept, setKept] = useState<{ id: string; name: string }[]>([]);
  useEffect(() => {
    if (!kept.length) return;
    const arrived = new Set(
      files
        .filter((file) => file.kind === "audio")
        .map((file) => file.filename),
    );
    const done = kept.filter((item) => arrived.has(item.name));
    if (!done.length) return;
    for (const item of done) void forgetRecording(item.id);
    setKept((old) => old.filter((item) => !arrived.has(item.name)));
  }, [files, kept]);
  const attachRecording = (file: File, keptId?: string) => {
    if (keptId) setKept((old) => [...old, { id: keptId, name: file.name }]);
    onAttach?.([file]);
  };
  const dictate = (next: string | ((current: string) => string)) => {
    revision.current++;
    if (draftKey) editDraft(draftKey);
    setValue(next);
  };
  const textarea = useRef<HTMLTextAreaElement>(null);
  const hasFiles = files.length > 0 || uploads.length > 0;
  const [showTray, setShowTray] = useState(hasFiles);
  useEffect(() => {
    if (hasFiles) setShowTray(true);
  }, [hasFiles]);
  const pasteSerial = useRef({ image: 0, text: 0 });
  const [pasted, setPasted] = useState<{
    key: string;
    text: string;
    before: string;
    start: number;
    end: number;
  }>();
  useEffect(() => {
    if (!pasted || disabled) return;
    const timer = setTimeout(() => setPasted(undefined), 10000);
    return () => clearTimeout(timer);
  }, [pasted, disabled]);
  const keepPastedText = () => {
    if (!pasted || disabled) return;
    const field = textarea.current;
    const unchanged = value === pasted.before;
    const start = unchanged
      ? pasted.start
      : (field?.selectionStart ?? value.length);
    const end = unchanged ? pasted.end : (field?.selectionEnd ?? start);
    onDiscardPasted?.(pasted.key);
    updateDraft(value.slice(0, start) + pasted.text + value.slice(end));
    setPasted(undefined);
    requestAnimationFrame(() => {
      field?.focus();
      field?.setSelectionRange(
        start + pasted.text.length,
        start + pasted.text.length,
      );
    });
  };
  useLayoutEffect(() => {
    if (textarea.current) {
      textarea.current.style.height = "auto";
      textarea.current.style.height = `${Math.min(textarea.current.scrollHeight, 200, window.innerHeight * 0.4)}px`;
    }
  }, [visibleValue]);
  const recordings = files.filter(
    (file) => file.kind === "audio" && file.transcript?.status !== "ready",
  );
  // One that failed or was cancelled isn't on its way: Retry or Remove is up to you.
  const stuck = recordings.filter((file) =>
    ["failed", "cancelled"].includes(file.transcript?.status ?? ""),
  );
  const onTheirWay = recordings.length - stuck.length;
  const waitingCount = uploads.filter((u) => !u.failed).length + onTheirWay;
  const waiting = waitingCount > 0;
  const blocked = waiting || stuck.length > 0;
  const fileCount = files.length + uploads.filter((u) => !u.failed).length;
  const uploadProgress = Math.round(
    (uploads.filter((u) => !u.failed).reduce((sum, u) => sum + u.percent, 0) +
      files.length * 100) /
      Math.max(1, fileCount),
  );
  const indeterminate =
    onTheirWay > 0 ||
    uploads.some(
      (u) => !u.failed && ["preparing", "reading"].includes(u.phase ?? ""),
    );
  useEffect(() => {
    if (pictureMode || coarse || fileCount >= 8) return;
    const listener = (event: KeyboardEvent) => {
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "u") {
        event.preventDefault();
        fileInput.current?.click();
      }
    };
    window.addEventListener("keydown", listener);
    return () => window.removeEventListener("keydown", listener);
  }, [pictureMode, coarse, fileCount]);
  const recordingReady = files.some(
    (file) => file.kind === "audio" && file.transcript?.status === "ready",
  );
  const budget = contextBudget(model, context?.reserve);
  const estimatedInput = Math.round(
    (context?.used_tokens ?? 0) + value.length * 0.3,
  );
  const contextWarning =
    files.some((f) => f.document || f.kind === "audio") &&
    context &&
    estimatedInput > budget.available
      ? `This message and its attachments may exceed the input allowance (${budget.available.toLocaleString()} tokens after reserving ${budget.reserve.toLocaleString()} for the response and 256 for safety). Lower Max output tokens in Chat controls, choose a larger context or remove an attachment.`
      : undefined;
  const warned =
    !!contextWarning ||
    attachmentIssues(files, uploads, model, context?.reserve).some(
      (issue) => issue.kind === "warning",
    );
  useLayoutEffect(() => {
    if (!imageCommand) return;
    revision.current++;
    photoEdit?.setActive(false);
    setImageMode(imageCommand.mode === "image");
    if (imageCommand.refinement) {
      setRefinement(imageCommand.refinement);
      setImageValue(imageCommand.refinement.job.prompt);
      if (draftKey) imageRefinements.set(draftKey, imageCommand.refinement);
    }
    onImageCommandApplied?.(imageCommand.key);
    requestAnimationFrame(() => {
      const field = textarea.current;
      if (field) {
        field.focus();
        field.setSelectionRange(field.value.length, field.value.length);
      }
    });
  }, [imageCommand?.key]); // eslint-disable-line react-hooks/exhaustive-deps
  const send = async () => {
    if (editing) {
      const submission = photoEdit.submission();
      if (
        !running &&
        !imageBusy &&
        imageStatus?.editing_available &&
        submission &&
        photoEdit.draft.text.trim()
      )
        await onImageSend?.(
          photoEdit.draft.text,
          1,
          undefined,
          undefined,
          submission,
        );
      return;
    }
    if (imageMode) {
      if (
        running ||
        imageBusy ||
        !imageAvailable ||
        !imageValue.trim() ||
        (!followup && (!validSeeds || !completeSeeds))
      )
        return;
      const submitted = imageValue,
        version = revision.current;
      const accepted = await onImageSend?.(
        submitted,
        followup ? 1 : count,
        !followup && fixedSeeds ? seeds.slice(0, count).map(Number) : undefined,
        refinement?.job.id,
        undefined,
        followup,
      );
      if (
        accepted !== false &&
        draftKey &&
        imageDrafts.get(draftKey) === submitted
      )
        imageDrafts.delete(draftKey);
      if (
        accepted !== false &&
        mounted.current &&
        revision.current === version
      ) {
        setImageValue("");
        setRefinement(undefined);
        setCreateFresh(false);
        if (draftKey) imageRefinements.delete(draftKey);
      }
      return;
    }
    if (!running && !disabled && !blocked && !warned && value.trim()) {
      // "@Watch the ferry times" typed out counts as picked.
      const led = tools && !tool ? ledBy(value) : null;
      const typed = value;
      const submitted = led?.text ?? value;
      const version = revision.current;
      const pasteKey = pasted?.key;
      const submission = draftKey
        ? beginDraftSend(draftKey, submitted, Boolean(optimistic))
        : undefined;
      const using = led?.tool ?? tool;
      if (optimistic) {
        setValue("");
        setTool(undefined);
      }
      const accepted = await onSend?.(submitted, using);
      if (accepted === false) {
        if (optimistic && mounted.current) setTool(using);
      } else if (!optimistic) setTool(undefined);
      if (submission) finishDraftSend(submission, accepted !== false);
      if (accepted !== false)
        uploads.filter((u) => u.failed).forEach((u) => onCancelUpload?.(u.id));
      if (accepted !== false && mounted.current)
        setPasted((old) => (old?.key === pasteKey ? undefined : old));
      if (!mounted.current || revision.current !== version) return;
      if (accepted === false && optimistic) setValue(submitted);
      else if (accepted !== false)
        setValue((draft) => (draft === typed ? "" : draft));
    }
  };
  const accept = fileAccept(
    attachmentExtensions,
    audioExtensions,
    transcriptionReady,
  );
  const begin = (text: string) => {
    updateDraft(text);
    textarea.current?.focus();
  };
  const use = (next: MessageTool) => {
    photoEdit?.setActive(false);
    setImageMode(false);
    setTool(next);
    textarea.current?.focus();
  };
  // The recordings this message asks about (picked with @, or "Ask" in one).
  const askedAbout = useAskedRecordings(draftKey);
  const askAbout = (recording: AskedRecording) => {
    if (draftKey && !asked.add(draftKey, recording))
      toast.error("A message can ask about five recordings.");
    textarea.current?.focus();
  };
  // "@" in the message box: tools and files by name.
  const [at, setAt] = useState<AtWord | null>(null);
  const [closedAt, setClosedAt] = useState<number>();
  const menu = useRef<ToolMenuKeys>(null);
  const menuId = useId();
  const [option, setOption] = useState<string>();
  const menuOpen = tools && !pictureMode && !!at && at.start !== closedAt;
  const menuShown = useLeaving(menuOpen, 120);
  const lastQuery = useRef("");
  if (at) lastQuery.current = at.query;
  const track = (field: HTMLTextAreaElement) => {
    if (!tools) return;
    const next =
      field.selectionStart === field.selectionEnd
        ? atWord(field.value, field.selectionStart)
        : null;
    setAt((old) =>
      old?.start === next?.start && old?.query === next?.query ? old : next,
    );
    if (!next) setClosedAt(undefined);
  };
  /** Take the "@…" back out of the text, then do what it stood for. */
  const instead = (then: () => void) => () => {
    if (at) {
      const [text, caret] = withoutAt(value, at);
      updateDraft(text);
      requestAnimationFrame(() =>
        textarea.current?.setSelectionRange(caret, caret),
      );
    }
    setAt(null);
    then();
  };
  const entry = (
    id: MessageTool,
    reason?: string,
  ): ToolEntry & { id: MessageTool } => ({
    id,
    label: TOOLS[id].label,
    note: TOOLS[id].note,
    icon: TOOLS[id].icon,
    words: TOOLS[id].words,
    reason,
    onPick: instead(() => use(id)),
  });
  const offline = webBlocked
    ? "Search is off in chats with a recording"
    : undefined;
  const watchReason =
    watchBlocked ??
    (hasFiles ? "It looks at the web, not at files" : undefined);
  const entries: ToolEntry[] = !menuShown
    ? []
    : [
        ...(onWebChange
          ? [
              entry("research", offline),
              entry("search", offline),
              entry("watch", watchReason),
            ]
          : []),
        ...(libraryControl ? [entry("library", libraryControl.reason)] : []),
        ...(transcriptionReady && model?.tools ? [entry("recordings")] : []),
        ...(images
          ? [
              {
                id: "image",
                label: "Create image",
                note: "Drawn on this Mac",
                icon: ImagePlus,
                words: "picture photo draw",
                reason: imageAvailable
                  ? undefined
                  : (imageStatus?.reason ?? "Connecting to the image service…"),
                onPick: instead(() => {
                  setTool(undefined);
                  toggleImage();
                  setCreateFresh(true);
                }),
              },
            ]
          : []),
        entry("word"),
        entry("excel"),
        entry("powerpoint"),
        {
          id: "schedule",
          label: "Schedule",
          note: "Ask it later, or again and again",
          icon: CalendarClock,
          words: "remind task daily weekly every",
          onPick: instead(() =>
            openSchedule({
              kind: "task",
              prompt: (at ? withoutAt(value, at)[0] : value).trim(),
            }),
          ),
        },
      ];
  const attachFile = (ref: string, name: string) =>
    instead(() => {
      // A picture is made ready for the model here, as one that's dropped in.
      if (onPick && kindOf(name) !== "image") return onPick(ref, name);
      void (async () => {
        try {
          const response = await fetch(
            `/api/files/download?ref=${encodeURIComponent(ref)}`,
          );
          if (!response.ok) throw new Error();
          const blob = await response.blob();
          onAttach?.([new File([blob], name, { type: blob.type })]);
        } catch {
          toast.error(`Couldn’t open ${name}. Try again.`);
        }
      })();
    })();
  const starters: Starter[] = recordingReady
    ? [
        {
          label: "Summarize",
          icon: STARTER_ICONS.summary,
          onPick: () => begin("Summarize this recording."),
        },
        {
          label: "Action items",
          icon: STARTER_ICONS.actions,
          onPick: () => begin("List action items from this recording."),
        },
        {
          label: "Decisions",
          icon: STARTER_ICONS.decisions,
          onPick: () => begin("List the decisions from this recording."),
        },
      ]
    : [
        ...(tools && onWebChange && !webBlocked
          ? [
              {
                label: TOOLS.research.label,
                icon: TOOLS.research.icon,
                onPick: () => use("research"),
              },
            ]
          : []),
        ...(onWebChange && !webBlocked
          ? [
              {
                label: "Today's news",
                icon: STARTER_ICONS.news,
                onPick: () => {
                  onWebChange(true);
                  begin(
                    "What are today's top news stories? Give me the key points with sources.",
                  );
                },
              },
            ]
          : []),
        ...(onAttach
          ? [
              {
                label: "Meeting notes",
                icon: STARTER_ICONS.notes,
                onPick: () => {
                  begin(MEETING_NOTES);
                  fileInput.current?.click();
                },
              },
            ]
          : []),
        ...(transcriptionReady
          ? [
              {
                label: "Transcribe a recording",
                icon: STARTER_ICONS.audio,
                onPick: () => fileInput.current?.click(),
              },
            ]
          : []),
        ...(libraryControl
          ? [
              {
                label: "Ask my files",
                icon: STARTER_ICONS.files,
                onPick: () => {
                  if (libraryControl.reason) setToolsOpen(true);
                  else {
                    libraryControl.onToggle(true);
                    textarea.current?.focus();
                  }
                },
              },
            ]
          : []),
      ];
  // "Let me know when … is back in stock", typed as a message: Watch does that, so it's
  // offered before it's sent.
  const hint =
    tools &&
    !!onWebChange &&
    !tool &&
    !pictureMode &&
    !watchReason &&
    !menuOpen &&
    asksToWatch(value);
  const hintShown = useLeaving(hint, 160);
  // An empty box has nothing to send: its button begins a conversation.
  const talks =
    !!onTalk &&
    !talking &&
    !running &&
    !disabled &&
    !blocked &&
    !pictureMode &&
    !tool &&
    !meeting &&
    !value.trim();
  // They're for an empty box: the first word puts them away.
  const beginnings = !pictureMode &&
    (suggestions || recordingReady) &&
    !value &&
    !tool &&
    (recordingReady || !fileCount) && (
      <Starters items={starters} list={phone && !recordingReady} />
    );
  return (
    <>
      {phone && beginnings}
      <form
        data-slot="composer"
        className="composer"
        data-mode={glow}
        data-running={glow && running ? "" : undefined}
        data-image-mode={pictureMode || undefined}
        data-photo-mode={editing || undefined}
        aria-label="Message"
        onSubmit={(event) => {
          event.preventDefault();
          void send();
        }}
      >
        {onPhotoFile && (
          <input
            type="file"
            hidden
            ref={photoInput}
            aria-label="Choose photo to edit"
            accept="image/png,image/jpeg,image/heic,image/heif,.png,.jpg,.jpeg,.heic,.heif"
            onChange={(event) => {
              const file = event.currentTarget.files?.[0];
              event.currentTarget.value = "";
              if (file) {
                setImageMode(false);
                onPhotoFile(file);
              }
            }}
          />
        )}
        {error && (
          <p role="alert" className="mb-3 text-sm text-danger">
            {error}
          </p>
        )}
        <input
          type="file"
          multiple
          hidden
          className="composer-file-input"
          ref={fileInput}
          aria-label="Attach files"
          disabled={fileCount >= 8}
          accept={accept}
          onChange={(event) => {
            onAttach?.(Array.from(event.target.files ?? []));
            event.target.value = "";
          }}
        />
        {editing && (
          <Suspense fallback={<p role="status">Preparing photo…</p>}>
            <PhotoReferenceTray
              editor={photoEdit}
              choose={() => photoInput.current?.click()}
            />
          </Suspense>
        )}
        {editing && !imageStatus?.editing_available && (
          <p role="status" className="mb-2 text-sm text-fg-2">
            Photo editing is unavailable on this server. Your draft is kept.
          </p>
        )}
        {followup && (
          <div
            data-slot="image-followup"
            className="mb-3 flex flex-wrap items-center gap-3 rounded-xl border border-line bg-surface-2 p-3"
          >
            <img
              src={`/api/images/jobs/${followup.id}/output/png`}
              alt="Image to edit"
              className="size-14 shrink-0 rounded-lg object-contain"
            />
            <div className="min-w-0 flex-1 text-sm">
              <p className="font-medium">Edit last image</p>
              <p className="text-xs text-fg-2">
                This photo will be used as the reference.
              </p>
            </div>
            <Button
              type="button"
              variant="outline"
              className="w-full sm:w-auto"
              onClick={() => setCreateFresh(true)}
            >
              Create image instead
            </Button>
          </div>
        )}
        {imageMode && refinement && (
          <div
            className="mb-3 flex w-fit max-w-full items-center gap-2 rounded-lg border border-line bg-surface-2 px-2 py-1 text-sm text-fg-2"
            data-slot="image-refinement"
          >
            <img
              className="size-8 rounded object-cover"
              src={`/api/images/jobs/${refinement.job.id}/output/png`}
              alt=""
            />
            <span>
              Refining image {refinement.position} · seed {refinement.job.seed}
            </span>
            <IconButton
              label="Remove refinement source"
              type="button"
              onClick={() => {
                revision.current++;
                setRefinement(undefined);
                if (draftKey) imageRefinements.delete(draftKey);
                textarea.current?.focus();
              }}
            >
              <X />
            </IconButton>
          </div>
        )}
        {onAttach && transcriptionReady && !pictureMode && (
          <UnfinishedRecordings onAttach={attachRecording} />
        )}
        {meeting && onAttach && (
          <MeetingRecorder
            onDone={attachRecording}
            onClose={() => {
              setMeeting(false);
              textarea.current?.focus();
            }}
          />
        )}
        {!pictureMode && (showTray || hasFiles) && (
          <Suspense
            fallback={
              <div className="attachment-tray-loading" role="status">
                Preparing files…
              </div>
            }
          >
            <AttachmentTray
              fixtures={attachmentFixtures}
              files={files}
              uploads={uploads}
              local={attachmentLocal}
              model={model}
              reserve={context?.reserve}
              contextWarning={contextWarning}
              onRemove={onRemove}
              onCancel={onCancelUpload}
              onRetry={onRetryUpload}
              onPreviewLoaded={onPreviewLoaded}
              visionModels={visionModels}
              onChooseModel={onChooseModel}
            />
          </Suspense>
        )}
        {menuShown && (
          <ToolMenu
            ref={menu}
            id={menuId}
            open={menuOpen}
            query={lastQuery.current}
            tools={entries}
            library={!!libraryControl}
            project={project}
            onFile={onAttach && fileCount < 8 ? attachFile : undefined}
            onRecording={
              transcriptionReady && model?.tools && draftKey
                ? (recording) => instead(() => askAbout(recording))()
                : undefined
            }
            onActive={setOption}
          />
        )}
        {hintShown && (
          <button
            type="button"
            className="composer-hint"
            data-state={hint ? "open" : "closed"}
            tabIndex={hint ? 0 : -1}
            aria-hidden={!hint || undefined}
            // The message box keeps the focus, and a phone its keyboard.
            onMouseDown={(event) => event.preventDefault()}
            onClick={() => use("watch")}
          >
            <Eye aria-hidden />
            Watch for this
          </button>
        )}
        <span className="sr-only" role="status">
          {hint ? "Watch can look for this and tell you when it happens." : ""}
        </span>
        {!pictureMode && pasted && (
          <p className="composer-paste-note" role="status">
            Long paste attached as a file.{" "}
            <button type="button" disabled={disabled} onClick={keepPastedText}>
              Keep as text
            </button>
            {!value.trim() && <span> Add a message to send it.</span>}
          </p>
        )}
        <textarea
          ref={textarea}
          autoFocus={autoFocus}
          aria-label={
            editing
              ? "Photo edit instruction"
              : imageMode
                ? "Image prompt"
                : model
                  ? `Message ${modelLabel(model)}`
                  : "Message"
          }
          placeholder={
            editing
              ? "Describe what to change…"
              : imageMode
                ? "Describe an image…"
                : askedAbout.length && (!tool || tool === "recordings")
                  ? `What do you want to know about ${askedAbout.length > 1 ? "them" : "it"}?`
                  : tool
                    ? TOOLS[tool].hint
                    : model || !disabled
                      ? placeholder
                      : "Choose a model to begin…"
          }
          aria-autocomplete={tools ? "list" : undefined}
          aria-controls={option ? menuId : undefined}
          aria-activedescendant={option}
          value={visibleValue}
          onChange={(event) => {
            updateDraft(event.target.value);
            track(event.target);
          }}
          onSelect={(event) => track(event.currentTarget)}
          onBlur={() => setAt(null)}
          onPaste={(event) => {
            const incoming = Array.from(event.clipboardData.files);
            if (incoming.length && onAttach) {
              event.preventDefault();
              photoEdit?.setActive(false);
              setImageMode(false);
              onAttach(
                incoming.map((file) => {
                  if (
                    !file.type.startsWith("image/") &&
                    !/\.(png|jpe?g|gif|webp|avif|heic|heif)$/i.test(file.name)
                  )
                    return file;
                  const ext =
                    file.name.match(
                      /\.(png|jpe?g|gif|webp|avif|heic|heif)$/i,
                    )?.[1] ?? "png";
                  return new File(
                    [file],
                    `Pasted image ${++pasteSerial.current.image}.${ext}`,
                    { type: file.type, lastModified: file.lastModified },
                  );
                }),
              );
              return;
            }
            const text = event.clipboardData.getData("text/plain");
            if (
              pictureMode ||
              text.length <= 4000 ||
              !onAttach ||
              !onDiscardPasted
            )
              return;
            event.preventDefault();
            const key = onAttach(
              [
                new File(
                  [text],
                  `Pasted text ${++pasteSerial.current.text}.txt`,
                  { type: "text/plain" },
                ),
              ],
              { characters: text.length },
            )?.[0];
            if (key)
              setPasted({
                key,
                text,
                before: value,
                start: event.currentTarget.selectionStart,
                end: event.currentTarget.selectionEnd,
              });
          }}
          onKeyDown={(event) => {
            if (menuOpen && option) {
              if (event.key === "Escape") {
                event.preventDefault();
                setClosedAt(at?.start);
                return;
              }
              if (menu.current?.key(event)) {
                event.preventDefault();
                return;
              }
            }
            if (
              event.key === "Backspace" &&
              tool &&
              !pictureMode &&
              event.currentTarget.selectionStart === 0 &&
              event.currentTarget.selectionEnd === 0
            ) {
              event.preventDefault();
              setTool(undefined);
              return;
            }
            if (!pictureMode && event.key === "ArrowUp" && !value) {
              event.preventDefault();
              window.dispatchEvent(new Event("workbench:edit-last"));
            }
            if (event.key === "Escape" && editing && !photoEdit.draft.text) {
              event.preventDefault();
              photoEdit.setActive(false);
            } else if (event.key === "Escape" && imageMode && !imageValue) {
              event.preventDefault();
              toggleImage();
            }
            if (event.key === "Escape" && running) {
              event.preventDefault();
              onStop?.();
            }
            if (
              event.key === "Enter" &&
              !event.shiftKey &&
              !event.nativeEvent.isComposing &&
              (!matchMedia("(pointer: coarse)").matches ||
                event.metaKey ||
                event.ctrlKey)
            ) {
              event.preventDefault();
              void send();
            }
          }}
          rows={1}
        />
        <div className="composer-keys">
          <div className="composer-tool-row-main">
            {!pictureMode && (
              <>
                <AddMenu
                  open={toolsOpen}
                  onOpenChange={setToolsOpen}
                  buttonRef={toolsButton}
                  accept={onAttach ? accept : undefined}
                  full={fileCount >= 8}
                  onFiles={onAttach}
                  onChooseFiles={() => fileInput.current?.click()}
                  web={web}
                  onWebChange={onWebChange}
                  webBlocked={webBlocked}
                  library={libraryControl}
                  images={images}
                  imageAvailable={imageAvailable}
                  imageReason={imageStatus?.reason ?? undefined}
                  photoAvailable={!!imageStatus?.editing_available}
                  onPhoto={
                    onPhotoFile ? () => photoInput.current?.click() : undefined
                  }
                  onImage={() => {
                    setToolsOpen(false);
                    toggleImage();
                    setCreateFresh(true);
                  }}
                  onRecord={
                    onAttach && transcriptionReady && canRecord()
                      ? () => {
                          setToolsOpen(false);
                          setMeeting(true);
                        }
                      : undefined
                  }
                  recording={meeting}
                  onResearch={
                    tools && onWebChange
                      ? () => {
                          setToolsOpen(false);
                          use("research");
                        }
                      : undefined
                  }
                  onWatch={
                    tools && onWebChange
                      ? () => {
                          setToolsOpen(false);
                          use("watch");
                        }
                      : undefined
                  }
                  watchReason={watchReason}
                />
                {phone && picker}
                <ToolChips
                  tool={tool}
                  onToolRemove={() => {
                    setTool(undefined);
                    textarea.current?.focus();
                  }}
                  recordings={askedAbout}
                  onRecordingRemove={(id) => {
                    if (draftKey) asked.remove(draftKey, id);
                    textarea.current?.focus();
                  }}
                  web={web && !webBlocked}
                  webDefault={webDefault}
                  webBlocked={webBlocked}
                  library={libraryControl}
                  onWebChange={onWebChange}
                  openTools={() => setToolsOpen(true)}
                  focusTools={() => toolsButton.current?.focus()}
                />
              </>
            )}
            {editing && (
              <>
                <Button
                  type="button"
                  variant="outline"
                  className="h-11 rounded-full"
                  onClick={() => photoInput.current?.click()}
                  aria-label="Replace photo"
                >
                  <Plus />
                </Button>
                <Button
                  type="button"
                  variant="ghost"
                  className="h-11 rounded-full gap-2 bg-brand-soft text-brand"
                  aria-label="Leave photo edit mode"
                  onClick={() => photoEdit.setActive(false)}
                >
                  <ImageIcon className="size-4" />
                  Edit photo
                  <X className="size-3" />
                </Button>
              </>
            )}
            {imageMode && (
              <Button
                type="button"
                variant="ghost"
                className="h-11 rounded-full gap-2 bg-brand-soft text-brand"
                aria-label="Leave image mode"
                aria-pressed
                onClick={toggleImage}
              >
                <ImageIcon className="size-4" />
                {followup ? "Edit image" : "Create image"}
                <X className="size-3" />
              </Button>
            )}
            {imageMode && !followup && (
              <>
                <DropdownMenu>
                  <DropdownMenuTrigger asChild>
                    <Button
                      type="button"
                      variant="outline"
                      className="h-11 rounded-full gap-1"
                      aria-label="Image count"
                    >
                      {count} image{count > 1 ? "s" : ""}
                      <ChevronDown className="size-3" />
                    </Button>
                  </DropdownMenuTrigger>
                  <DropdownMenuContent>
                    {[1, 2, 3].map((n) => (
                      <DropdownMenuItem key={n} onSelect={() => setCount(n)}>
                        {n} image{n > 1 ? "s" : ""}
                      </DropdownMenuItem>
                    ))}
                  </DropdownMenuContent>
                </DropdownMenu>
                <DropdownMenu>
                  <DropdownMenuTrigger asChild>
                    <IconButton label="Image options" type="button">
                      <MoreHorizontal />
                    </IconButton>
                  </DropdownMenuTrigger>
                  <DropdownMenuContent
                    className="p-3"
                    onCloseAutoFocus={(event) => {
                      event.preventDefault();
                      textarea.current?.focus();
                    }}
                  >
                    <p className="mb-2 text-sm font-medium">
                      Seed · {fixedSeeds ? "Fixed" : "Automatic"}
                    </p>
                    <p className="mb-2 max-w-60 text-xs text-fg-2">
                      Leave every field empty for a new result. To repeat an
                      image, set one seed for each image.
                    </p>
                    {Array.from({ length: count }, (_, i) => (
                      <label key={i} className="mb-2 block text-xs">
                        Seed {i + 1}
                        <input
                          className="mt-1 block h-11 w-full rounded-md border border-line bg-surface-2 px-2 text-base"
                          aria-label={`Seed ${i + 1}`}
                          inputMode="numeric"
                          placeholder="Automatic"
                          value={seeds[i]}
                          onChange={(event) =>
                            setSeeds((old) =>
                              old.map((seed, n) =>
                                n === i ? event.target.value : seed,
                              ),
                            )
                          }
                        />
                      </label>
                    ))}
                    {(!validSeeds || !completeSeeds) && (
                      <p role="alert" className="text-xs text-danger">
                        Use 0–4,294,967,295 for every image, or leave all seeds
                        empty.
                      </p>
                    )}
                  </DropdownMenuContent>
                </DropdownMenu>
              </>
            )}
            <div className="composer-send-tools">
              {imageMode && (
                <span className="hidden text-xs text-fg-3 md:inline">
                  {imageStatus?.model ?? "FLUX.2 klein"} ·{" "}
                  {imageStatus?.width ?? 1024}²
                </span>
              )}
              {!pictureMode && context && (
                <ContextMeter
                  used={estimatedInput}
                  total={context.context_length}
                  available={budget.available}
                  model={model ? modelLabel(model) : undefined}
                  room={moreRoom(model)}
                  grows={model?.context_grows}
                  onRoom={onRoom}
                  onNewChat={onNewChat}
                />
              )}
              {!pictureMode && !phone && picker}
              {!pictureMode && !running && !talking && (
                <DictateButton
                  value={value}
                  onValue={dictate}
                  transcriptionReady={transcriptionReady}
                  disabled={disabled}
                />
              )}
              <Tooltip>
                <TooltipTrigger asChild>
                  <span
                    className="composer-send-wrap"
                    tabIndex={blocked ? 0 : undefined}
                  >
                    {waiting && !pictureMode && (
                      <svg
                        className="composer-send-ring"
                        data-indeterminate={indeterminate || undefined}
                        role="progressbar"
                        aria-label={`Waiting for ${waitingCount} ${waitingCount === 1 ? "file" : "files"}`}
                        aria-valuenow={
                          indeterminate ? undefined : uploadProgress
                        }
                        aria-valuemin={0}
                        aria-valuemax={100}
                      >
                        <rect />
                        <rect
                          pathLength="100"
                          strokeDasharray={`${indeterminate ? 24 : uploadProgress} 100`}
                        />
                      </svg>
                    )}
                    <Button
                      type={running || talks ? "button" : "submit"}
                      size="icon"
                      aria-label={
                        running
                          ? "Stop generating"
                          : talks
                            ? "Talk with Aether"
                            : editing
                              ? "Edit photo"
                              : imageMode
                                ? followup
                                  ? "Edit image"
                                  : "Create image"
                                : "Send message"
                      }
                      disabled={
                        !running &&
                        !talks &&
                        (editing
                          ? imageBusy ||
                            !imageStatus?.editing_available ||
                            photoEdit.draft.input?.phase !== "ready" ||
                            !photoEdit.draft.input.reference?.available ||
                            !photoEdit.draft.text.trim()
                          : imageMode
                            ? imageBusy ||
                              !imageAvailable ||
                              !imageValue.trim() ||
                              (!followup && (!validSeeds || !completeSeeds))
                            : disabled || blocked || warned || !value.trim())
                      }
                      onClick={running ? onStop : talks ? onTalk : undefined}
                      className={`size-11 rounded-full disabled:bg-surface-3 disabled:text-fg-2 disabled:opacity-100 ${running ? "bg-surface-3 text-fg" : "bg-brand-fill text-on-brand-fill"}`}
                    >
                      <span
                        key={running ? "stop" : talks ? "talk" : "send"}
                        data-slot="send-icon"
                      >
                        {running ? (
                          <Square />
                        ) : talks ? (
                          <AudioLines />
                        ) : (
                          <ArrowUp />
                        )}
                      </span>
                    </Button>
                  </span>
                </TooltipTrigger>
                <TooltipContent>
                  {editing
                    ? "Edit photo"
                    : imageMode
                      ? !followup && (!validSeeds || !completeSeeds)
                        ? "Set one valid seed for each image, or leave all empty"
                        : followup
                          ? "Edit image"
                          : "Create image"
                      : waiting
                        ? `Waiting for ${waitingCount} ${waitingCount === 1 ? "file" : "files"}`
                        : stuck.length
                          ? "Retry or remove the recording that isn't ready"
                          : running
                            ? "Stop generating"
                            : talks
                              ? "Talk with Aether"
                              : "Send message"}
                </TooltipContent>
              </Tooltip>
            </div>
          </div>
        </div>
      </form>
      {!phone && beginnings}
    </>
  );
}
