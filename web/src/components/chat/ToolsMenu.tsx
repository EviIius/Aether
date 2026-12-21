import { Brain, BookOpen, Globe, ImageIcon, Mic, Wrench } from "lucide-react";
import { Button } from "@/components/ui/button";
import {
  DropdownMenu,
  DropdownMenuTrigger,
  DropdownMenuContent,
  DropdownMenuCheckboxItem,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuRadioGroup,
  DropdownMenuRadioItem,
} from "@/components/ui/dropdown-menu";
import type { Model } from "@/lib/api";
import type { LibraryControl } from "./LibraryControl";
import { thinkingLabel, thinkingName } from "@/lib/chat-presentation";
import { segments } from "@/lib/segments";

export type LibraryTools = React.ComponentProps<typeof LibraryControl>;
export function ToolsMenu({
  open,
  onOpenChange,
  buttonRef,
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
  model,
  thinkValue,
  onThinkChange,
  onRecord,
  recording = false,
}: {
  open: boolean;
  onOpenChange: (value: boolean) => void;
  buttonRef: React.RefObject<HTMLButtonElement | null>;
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
  model?: Model;
  thinkValue?: string;
  onThinkChange?: (value: string | null) => void;
  /** Record a meeting from this device's microphone (when it can, and the Mac transcribes). */
  onRecord?: () => void;
  recording?: boolean;
}) {
  const levels = model?.reasoning?.options ?? [];
  // When the model names its default level, that level stands for "send nothing", so the
  // row is just the model's levels (Qwen4: Off … Max, High marked as its default).
  const fallback = model?.reasoning?.default;
  const preset = fallback && levels.includes(fallback) ? fallback : undefined;
  return (
    <DropdownMenu modal={false} open={open} onOpenChange={onOpenChange}>
      <DropdownMenuTrigger asChild>
        <Button
          ref={buttonRef}
          type="button"
          variant="outline"
          disabled={
            !onWebChange &&
            !library &&
            !images &&
            !model?.reasoning &&
            !thinkValue &&
            !onRecord
          }
          className="composer-tools"
          aria-label="Tools"
        >
          <Wrench />
          <span>Tools</span>
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent
        side="top"
        sideOffset={8}
        align="start"
        className="composer-tools-menu"
        aria-label="Tools"
      >
        <DropdownMenuLabel className="composer-tools-heading">
          Tools
        </DropdownMenuLabel>
        <div className="composer-tools-actions">
          {onWebChange && (
            <DropdownMenuCheckboxItem
              checked={web && !webBlocked}
              disabled={webBlocked}
              onSelect={(e) => e.preventDefault()}
              onCheckedChange={onWebChange}
              className="composer-tool-row"
              aria-label="Search the web"
              aria-description={
                webBlocked
                  ? "Search is off in chats with a recording"
                  : undefined
              }
            >
              <Globe />
              <span>
                <b>Search the web</b>
                <small>
                  {webBlocked
                    ? "Search is off in chats with a recording"
                    : "Look things up while answering"}
                </small>
              </span>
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
              disabled={!library.enabled && !!library.reason}
              onSelect={(e) => e.preventDefault()}
              onCheckedChange={library.onToggle}
              className="composer-tool-row"
              aria-label="Library"
              aria-description={library.reason}
            >
              <BookOpen />
              <span>
                <b>Library</b>
                <small>
                  {library.reason ?? "Answer from your saved files"}
                </small>
              </span>
              <i
                className="composer-switch"
                data-on={library.enabled}
                aria-hidden
              />
            </DropdownMenuCheckboxItem>
          )}
          {images && (
            <DropdownMenuItem
              disabled={!imageAvailable}
              className="composer-tool-row"
              onSelect={onImage}
              aria-label="Create image"
              aria-description={!imageAvailable ? imageReason : undefined}
            >
              <ImageIcon />
              <span>
                <b>Create image</b>
                <small>
                  {!imageAvailable
                    ? (imageReason ?? "Connecting to the image service…")
                    : "Describe it and get pictures in the chat"}
                </small>
              </span>
            </DropdownMenuItem>
          )}
          {onRecord && (
            <DropdownMenuItem
              disabled={recording}
              className="composer-tool-row"
              onSelect={onRecord}
              aria-label="Record a meeting"
            >
              <Mic />
              <span>
                <b>Record a meeting</b>
                <small>
                  {recording
                    ? "Recording now"
                    : "Record here, then your Mac transcribes it"}
                </small>
              </span>
            </DropdownMenuItem>
          )}
          {images && onPhoto && (
            <DropdownMenuItem
              disabled={!photoAvailable}
              className="composer-tool-row"
              onSelect={onPhoto}
              aria-label="Edit photo"
              aria-description={
                !photoAvailable
                  ? "Photo editing is unavailable on this server"
                  : undefined
              }
            >
              <ImageIcon />
              <span>
                <b>Edit photo</b>
                <small>Choose one photo and describe a change</small>
              </span>
            </DropdownMenuItem>
          )}
        </div>
        {(model?.reasoning || thinkValue) && (
          <div className="composer-thinking">
            <DropdownMenuLabel className="composer-thinking-label flex items-center gap-2">
              <Brain className="size-4" />
              Thinking
            </DropdownMenuLabel>
            <DropdownMenuRadioGroup
              className="composer-thinking-levels"
              data-segments
              ref={segments}
              value={thinkValue ?? preset ?? "auto"}
              aria-label="Thinking"
              onValueChange={(level) =>
                onThinkChange?.(
                  level === "auto" || level === preset ? null : level,
                )
              }
              onKeyDown={(e) => {
                if (!["ArrowLeft", "ArrowRight"].includes(e.key)) return;
                const items = [
                  ...e.currentTarget.querySelectorAll<HTMLElement>(
                    '[role="menuitemradio"]',
                  ),
                ];
                const index = items.indexOf(
                  document.activeElement as HTMLElement,
                );
                if (index >= 0) {
                  e.preventDefault();
                  items[
                    (index + (e.key === "ArrowRight" ? 1 : items.length - 1)) %
                      items.length
                  ].focus();
                }
              }}
            >
              {(preset ? levels : ["auto", ...levels]).map((level) => (
                <DropdownMenuRadioItem
                  key={level}
                  value={level}
                  onSelect={(e) => e.preventDefault()}
                  data-default={level === preset || undefined}
                  title={
                    level === preset
                      ? `${thinkingName(level, levels)} (model default)`
                      : thinkingName(level, levels)
                  }
                  aria-label={
                    level === preset
                      ? `${thinkingName(level, levels)}, model default`
                      : thinkingName(level, levels)
                  }
                >
                  {level === "auto" ? "Default" : thinkingLabel(level, levels)}
                  {level === preset && (
                    <small className="composer-thinking-default">default</small>
                  )}
                </DropdownMenuRadioItem>
              ))}
            </DropdownMenuRadioGroup>
          </div>
        )}
      </DropdownMenuContent>
    </DropdownMenu>
  );
}
