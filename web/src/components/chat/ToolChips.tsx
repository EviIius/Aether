import { Globe, GlobeX, X } from "lucide-react";
import { LibraryControl } from "./LibraryControl";
import type { LibraryTools } from "./AddMenu";
import { TOOLS, type MessageTool } from "@/lib/tools";
/** Chips for what this chat does differently: search, the Library; and first, what the
 * next message alone is sent with. Thinking shows beside the model's name instead. */
export function ToolChips({
  tool,
  onToolRemove,
  web,
  library,
  webDefault = false,
  webBlocked = false,
  onWebChange,
  openTools,
  focusTools,
}: {
  tool?: MessageTool;
  onToolRemove?: () => void;
  web: boolean;
  library?: LibraryTools;
  /** Settings › Web search › "Search on for new chats". Chips show where a chat
   * differs from it: "Search" when on against the default, "Web off" when off. */
  webDefault?: boolean;
  webBlocked?: boolean;
  onWebChange?: (value: boolean) => void;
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
        aria-label={removeLabel ?? `Turn ${kind} off`}
        onClick={() => {
          remove();
          focusTools();
        }}
      >
        <X />
      </button>
    </span>
  );
  // These look on the web whatever the chat's switch says.
  const looks = tool === "research" || tool === "search" || tool === "watch";
  const webOff = !web && webDefault && !webBlocked && !!onWebChange && !looks;
  const webOn = web && !webDefault && !looks;
  if (!tool && !webOn && !webOff && !library?.enabled) return null;
  const Icon = tool && TOOLS[tool].icon;
  return (
    <div className="composer-active-tools">
      {tool && Icon && (
        <span
          className="composer-tool-chip"
          key={tool}
          data-slot="message-tool"
          data-tool={tool}
        >
          <span className="chip-name">
            <Icon aria-hidden />
            <span className="chip-label">{TOOLS[tool].label}</span>
          </span>
          <button
            type="button"
            aria-label={`Remove ${TOOLS[tool].label}`}
            onClick={onToolRemove}
          >
            <X />
          </button>
        </span>
      )}
      {webOn && chip("Search", "Search", <Globe />, () => onWebChange?.(false))}
      {webOff &&
        chip(
          "Web",
          "Web off",
          <GlobeX />,
          () => onWebChange?.(true),
          "Turn web search back on",
        )}
      {library?.enabled && !looks && (
        <LibraryControl {...library} compact onDisabled={focusTools} />
      )}
    </div>
  );
}
