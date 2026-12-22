import type { ComponentType, ReactNode, RefObject } from "react";
import {
  BookOpen,
  Camera,
  Eye,
  Globe,
  ImageIcon,
  ImagePlus,
  Mic,
  Paperclip,
  Plus,
  Telescope,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import {
  Drawer,
  DrawerContent,
  DrawerDescription,
  DrawerTitle,
} from "@/components/ui/drawer";
import {
  DropdownMenu,
  DropdownMenuCheckboxItem,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { Switch } from "@/components/ui/switch";
import { SheetHead } from "@/components/app/SheetHead";
import { useMediaQuery } from "@/hooks/useMediaQuery";
import { focusBack } from "@/lib/focus-back";
import { TOOLS } from "@/lib/tools";
import type { LibraryControl } from "./LibraryControl";

export type LibraryTools = React.ComponentProps<typeof LibraryControl>;

const LABEL = "Add files and tools";
const RESEARCH_NOTE = TOOLS.research.note;

/** One + for everything that goes with a message: files, where answers come from, and
 * what to make. A sheet on a phone, a menu on a computer. */
export function AddMenu({
  open,
  onOpenChange,
  buttonRef,
  accept,
  full = false,
  onFiles,
  onChooseFiles,
  web,
  onWebChange,
  webBlocked,
  library,
  images,
  imageAvailable,
  imageReason,
  onImage,
  onPhoto,
  photoAvailable = false,
  onRecord,
  recording = false,
  onResearch,
  onWatch,
  watchReason,
}: {
  open: boolean;
  onOpenChange: (value: boolean) => void;
  buttonRef: RefObject<HTMLButtonElement | null>;
  /** What the file picker takes; nothing when files can't be attached here. */
  accept?: string;
  /** Eight files are attached already. */
  full?: boolean;
  onFiles?: (files: File[]) => void;
  /** Opens the computer's file picker. */
  onChooseFiles?: () => void;
  web: boolean;
  onWebChange?: (value: boolean) => void;
  webBlocked: boolean;
  library?: LibraryTools;
  images: boolean;
  imageAvailable: boolean;
  imageReason?: string;
  onImage: () => void;
  onPhoto?: () => void;
  photoAvailable?: boolean;
  /** Record a meeting from this device's microphone (when it can, and the Mac transcribes). */
  onRecord?: () => void;
  recording?: boolean;
  /** Make this one message deep research. */
  onResearch?: () => void;
  /** Make it a watch: Aether looks by itself, and tells you when. */
  onWatch?: () => void;
  /** Why it can't be one here. */
  watchReason?: string;
}) {
  const phone = useMediaQuery("(max-width: 639px)");
  const files = !!onFiles && accept !== undefined;
  const nothing =
    !files &&
    !onWebChange &&
    !library &&
    !images &&
    !onRecord &&
    !onResearch &&
    !onWatch;
  const watchNote = watchReason ?? TOOLS.watch.note;
  const button = (
    <Button
      ref={buttonRef}
      type="button"
      variant="ghost"
      className="composer-add"
      aria-label={LABEL}
      disabled={nothing}
      onClick={phone ? () => onOpenChange(true) : undefined}
      aria-haspopup={phone ? "dialog" : undefined}
      aria-expanded={phone ? open : undefined}
    >
      <Plus data-open={open || undefined} />
    </Button>
  );
  const webNote = webBlocked
    ? "Search is off in chats with a recording"
    : undefined;
  const libraryOff = !!library && !library.enabled && !!library.reason;
  const imageNote = imageAvailable
    ? undefined
    : (imageReason ?? "Connecting to the image service…");
  const photoNote = photoAvailable
    ? undefined
    : "Photo editing is unavailable on this server";

  if (!phone)
    return (
      <DropdownMenu modal={false} open={open} onOpenChange={onOpenChange}>
        <DropdownMenuTrigger asChild>{button}</DropdownMenuTrigger>
        <DropdownMenuContent
          side="top"
          sideOffset={10}
          align="start"
          className="add-menu"
          aria-label={LABEL}
        >
          {files && (
            <DropdownMenuItem disabled={full} onSelect={onChooseFiles}>
              <Paperclip />
              <Words title={full ? "8 files is the limit" : "Add files"} />
              <kbd className="add-menu-key" aria-hidden>
                ⌘U
              </kbd>
            </DropdownMenuItem>
          )}
          {files && (onWebChange || library) && <DropdownMenuSeparator />}
          {onWebChange && (
            <DropdownMenuCheckboxItem
              checked={web && !webBlocked}
              disabled={webBlocked}
              onSelect={(event) => event.preventDefault()}
              onCheckedChange={onWebChange}
              aria-label="Search the web"
              aria-description={webNote}
            >
              <Globe />
              <Words title="Search the web" note={webNote} />
              <i
                className="composer-switch"
                data-on={web && !webBlocked}
                aria-hidden
              />
            </DropdownMenuCheckboxItem>
          )}
          {library && (
            <DropdownMenuCheckboxItem
              checked={library.enabled}
              disabled={libraryOff}
              onSelect={(event) => event.preventDefault()}
              onCheckedChange={library.onToggle}
              aria-label="Library"
              aria-description={library.reason}
            >
              <BookOpen />
              <Words title="Library" note={library.reason} />
              <i
                className="composer-switch"
                data-on={library.enabled}
                aria-hidden
              />
            </DropdownMenuCheckboxItem>
          )}
          {(onResearch || onWatch || onRecord || images) &&
            (files || onWebChange || library) && <DropdownMenuSeparator />}
          {onResearch && (
            <DropdownMenuItem
              disabled={webBlocked}
              onSelect={onResearch}
              aria-label="Deep research"
              aria-description={webNote ?? RESEARCH_NOTE}
            >
              <Telescope />
              <Words title="Deep research" note={webNote ?? RESEARCH_NOTE} />
            </DropdownMenuItem>
          )}
          {onWatch && (
            <DropdownMenuItem
              disabled={!!watchReason}
              onSelect={onWatch}
              aria-label="Watch"
              aria-description={watchNote}
            >
              <Eye />
              <Words title="Watch" note={watchNote} />
            </DropdownMenuItem>
          )}
          {onRecord && (
            <DropdownMenuItem
              disabled={recording}
              onSelect={onRecord}
              aria-label="Record a meeting"
            >
              <Mic />
              <Words
                title="Record a meeting"
                note={recording ? "Recording now" : undefined}
              />
            </DropdownMenuItem>
          )}
          {images && (
            <DropdownMenuItem
              disabled={!imageAvailable}
              onSelect={onImage}
              aria-label="Create image"
              aria-description={imageNote}
            >
              <ImagePlus />
              <Words title="Create image" note={imageNote} />
            </DropdownMenuItem>
          )}
          {images && onPhoto && (
            <DropdownMenuItem
              disabled={!photoAvailable}
              onSelect={onPhoto}
              aria-label="Edit photo"
              aria-description={photoNote}
            >
              <ImageIcon />
              <Words title="Edit photo" note={photoNote} />
            </DropdownMenuItem>
          )}
        </DropdownMenuContent>
      </DropdownMenu>
    );

  const close = () => onOpenChange(false);
  const picked = (event: React.ChangeEvent<HTMLInputElement>) => {
    const chosen = Array.from(event.currentTarget.files ?? []);
    event.currentTarget.value = "";
    if (!chosen.length) return;
    onFiles?.(chosen);
    close();
  };
  return (
    <>
      {button}
      <Drawer open={open} onOpenChange={onOpenChange}>
        <DrawerContent
          className="drawer-sheet add-sheet"
          onCloseAutoFocus={focusBack(buttonRef)}
        >
          <SheetHead onClose={close} closeLabel="Close">
            <DrawerTitle>Add to chat</DrawerTitle>
            <DrawerDescription className="sr-only">
              Files, where answers come from, and what to make
            </DrawerDescription>
          </SheetHead>
          <div className="drawer-body">
            {files && (
              <div className="inset-group" role="group" aria-label="Files">
                <PickRow icon={Paperclip} disabled={full}>
                  {full ? "8 files is the limit" : "Photos and files"}
                  <input
                    type="file"
                    multiple
                    accept={accept}
                    disabled={full}
                    onChange={picked}
                  />
                </PickRow>
                <PickRow icon={Camera} disabled={full}>
                  Take a photo
                  <input
                    type="file"
                    accept="image/*"
                    capture="environment"
                    disabled={full}
                    onChange={picked}
                  />
                </PickRow>
              </div>
            )}
            {(onWebChange || library) && (
              <div
                className="inset-group"
                role="group"
                aria-label="Where answers come from"
              >
                {onWebChange && (
                  <ToggleRow
                    icon={Globe}
                    title="Search the web"
                    note={webNote}
                    checked={web && !webBlocked}
                    disabled={webBlocked}
                    onChange={onWebChange}
                  />
                )}
                {library && (
                  <ToggleRow
                    icon={BookOpen}
                    title="Library"
                    note={library.reason ?? "Your saved files"}
                    checked={library.enabled}
                    disabled={libraryOff}
                    onChange={library.onToggle}
                  />
                )}
              </div>
            )}
            {(onResearch || onWatch || onRecord || images) && (
              <div className="inset-group" role="group" aria-label="Make">
                {onResearch && (
                  <ActionRow
                    icon={Telescope}
                    title="Deep research"
                    note={webNote ?? RESEARCH_NOTE}
                    disabled={webBlocked}
                    onSelect={() => {
                      close();
                      onResearch();
                    }}
                  />
                )}
                {onWatch && (
                  <ActionRow
                    icon={Eye}
                    title="Watch"
                    note={watchNote}
                    disabled={!!watchReason}
                    onSelect={() => {
                      close();
                      onWatch();
                    }}
                  />
                )}
                {onRecord && (
                  <ActionRow
                    icon={Mic}
                    title="Record a meeting"
                    note={
                      recording ? "Recording now" : "Your Mac transcribes it"
                    }
                    disabled={recording}
                    onSelect={() => {
                      close();
                      onRecord();
                    }}
                  />
                )}
                {images && (
                  <ActionRow
                    icon={ImagePlus}
                    title="Create image"
                    note={imageNote}
                    disabled={!imageAvailable}
                    onSelect={() => {
                      close();
                      onImage();
                    }}
                  />
                )}
                {images && onPhoto && (
                  <ActionRow
                    icon={ImageIcon}
                    title="Edit photo"
                    note={photoNote}
                    disabled={!photoAvailable}
                    onSelect={() => {
                      close();
                      onPhoto();
                    }}
                  />
                )}
              </div>
            )}
          </div>
        </DrawerContent>
      </Drawer>
    </>
  );
}

function Words({ title, note }: { title: string; note?: string }) {
  return (
    <span className="add-words">
      <b>{title}</b>
      {note && <small>{note}</small>}
    </span>
  );
}

type Icon = ComponentType<{ className?: string }>;

/** A row over a file input: the tap opens the phone's own picker, with nothing between. */
function PickRow({
  icon: Icon,
  disabled,
  children,
}: {
  icon: Icon;
  disabled?: boolean;
  children: ReactNode;
}) {
  return (
    <label className="drawer-row" data-disabled={disabled || undefined}>
      <Icon />
      <span className="drawer-row-text">{children}</span>
    </label>
  );
}

function ToggleRow({
  icon: Icon,
  title,
  note,
  checked,
  disabled,
  onChange,
}: {
  icon: Icon;
  title: string;
  note?: string;
  checked: boolean;
  disabled?: boolean;
  onChange?: (value: boolean) => void;
}) {
  return (
    <label className="drawer-row" data-disabled={disabled || undefined}>
      <Icon />
      <span className="drawer-row-text">
        {title}
        {note && <small>{note}</small>}
      </span>
      <Switch
        aria-label={title}
        aria-description={note}
        checked={checked}
        disabled={disabled}
        onCheckedChange={onChange}
      />
    </label>
  );
}

function ActionRow({
  icon: Icon,
  title,
  note,
  disabled,
  onSelect,
}: {
  icon: Icon;
  title: string;
  note?: string;
  disabled?: boolean;
  onSelect: () => void;
}) {
  return (
    <button
      type="button"
      className="drawer-row"
      aria-label={title}
      aria-description={note}
      disabled={disabled}
      onClick={onSelect}
    >
      <Icon />
      <span className="drawer-row-text">
        {title}
        {note && <small>{note}</small>}
      </span>
    </button>
  );
}
