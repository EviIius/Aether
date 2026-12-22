import { Globe, GlobeX, X } from "lucide-react";
import { LibraryControl } from "./LibraryControl";
import type { LibraryTools } from "./AddMenu";
/** Chips for what this chat does differently: search, the Library. Thinking shows beside
 * the model's name instead. */
export function ToolChips({
  web,
  library,
  webDefault = false,
  webBlocked = false,
  onWebChange,
  openTools,
  focusTools,
}: {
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
  const webOff = !web && webDefault && !webBlocked && !!onWebChange;
  if (!(web && !webDefault) && !webOff && !library?.enabled) return null;
  return (
    <div className="composer-active-tools">
      {web &&
        !webDefault &&
        chip("Search", "Search", <Globe />, () => onWebChange?.(false))}
      {webOff &&
        chip(
          "Web",
          "Web off",
          <GlobeX />,
          () => onWebChange?.(true),
          "Turn web search back on",
        )}
      {library?.enabled && (
        <LibraryControl {...library} compact onDisabled={focusTools} />
      )}
    </div>
  );
}
