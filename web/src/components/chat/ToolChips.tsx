import { Brain, Globe, GlobeX, X } from "lucide-react";
import { LibraryControl } from "./LibraryControl";
import type { LibraryTools } from "./ToolsMenu";
import { thinkingLabel } from "@/lib/chat-presentation";
export function ToolChips({
  web,
  library,
  thinkValue,
  levels,
  webDefault = false,
  webBlocked = false,
  onWebChange,
  onThinkChange,
  openTools,
  focusTools,
}: {
  web: boolean;
  library?: LibraryTools;
  thinkValue?: string;
  /** The model's thinking levels, so a level reads the same as in the Tools menu. */
  levels?: readonly string[];
  /** Settings › Web search › "Search on for new chats". Chips show where a chat
   * differs from it: "Search" when on against the default, "Web off" when off. */
  webDefault?: boolean;
  webBlocked?: boolean;
  onWebChange?: (value: boolean) => void;
  onThinkChange?: (value: string | null) => void;
  openTools: () => void;
  focusTools: () => void;
}) {
  const chip = (
    kind: string,
    label: string,
    icon: React.ReactNode,
    remove: () => void,
    removeLabel?: string,
  ) => (
    <span className="composer-tool-chip" key={kind} data-slot="tool-chip">
      <button type="button" onClick={openTools} aria-label={label}>
        {icon}
        <span className="chip-label">{label}</span>
      </button>
      <button
        type="button"
        aria-label={
          removeLabel ??
          (kind === "Thinking"
            ? "Use model default thinking"
            : `Turn ${kind} off`)
        }
        onClick={() => {
          remove();
          focusTools();
        }}
      >
        <X />
      </button>
    </span>
  );
  return (
    <div className="composer-active-tools">
      {web &&
        !webDefault &&
        chip("Search", "Search", <Globe />, () => onWebChange?.(false))}
      {!web &&
        webDefault &&
        !webBlocked &&
        onWebChange &&
        chip(
          "Web",
          "Web off",
          <GlobeX />,
          () => onWebChange(true),
          "Turn web search back on",
        )}
      {library?.enabled && (
        <LibraryControl {...library} compact onDisabled={focusTools} />
      )}
      {thinkValue &&
        chip(
          "Thinking",
          thinkValue === "off"
            ? "No thinking"
            : `Think · ${thinkingLabel(thinkValue, levels)}`,
          <Brain />,
          () => onThinkChange?.(null),
        )}
    </div>
  );
}
