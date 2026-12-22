import { Copy } from "lucide-react";
import { Button } from "@/components/ui/button";
import { SettingGroup, SwitchRow } from "./rows";
import { CopyFeedback } from "@/components/chat/CopyFeedback";
import { useCopyFeedback } from "@/hooks/useCopyFeedback";

export const LOCAL_ENDPOINT = "http://127.0.0.1:8787/mcp";

/** The address other devices on the tailnet use, or null when this page is local. */
export function tailnetEndpoint(origin: string) {
  try {
    const { hostname, protocol } = new URL(origin);
    if (["localhost", "127.0.0.1", "[::1]"].includes(hostname)) return null;
    return protocol === "https:" ? `${origin.replace(/\/$/, "")}/mcp` : null;
  } catch {
    return null;
  }
}

function CopyLine({ label, value }: { label: string; value: string }) {
  const { copied, failed, copy } = useCopyFeedback();
  return (
    <div className="space-y-1">
      <p className="text-xs text-fg-3">{label}</p>
      <div className="flex items-center gap-2">
        {/* Long addresses scroll sideways on a phone, so keyboards can reach them too. */}
        <code
          data-slot="copy-value"
          tabIndex={0}
          className="min-w-0 flex-1 overflow-x-auto rounded-md border border-line bg-surface-2 px-3 py-2 text-sm whitespace-nowrap"
        >
          {value}
        </code>
        <Button
          variant="outline"
          className="min-h-11 shrink-0"
          aria-label={`Copy: ${label}`}
          onClick={() => void copy(value)}
        >
          {!copied && <Copy aria-hidden className="size-4" />}
          <CopyFeedback copied={copied} failed={failed} />
          Copy
        </Button>
      </div>
    </div>
  );
}

export function ConnectedAppsPane({
  enabled,
  onEnabledChange,
  origin,
  agent = true,
  onAgentChange,
}: {
  enabled: boolean;
  onEnabledChange: (value: boolean) => void;
  origin: string;
  agent?: boolean;
  onAgentChange?: (value: boolean) => void;
}) {
  const tailnet = tailnetEndpoint(origin);
  return (
    <>
      <p className="set-intro">
        Claude and other AI apps can read your recordings' transcripts through
        Aether's MCP server: list them, search them and read them. They can't
        change anything or see your chats, and every read is listed in Activity.
      </p>
      <SettingGroup label="Reading transcripts">
        {" "}
        <SwitchRow
          title={"Let connected apps read transcripts"}
          hint={"Off: apps stay connected, but every read is refused."}
          checked={enabled}
          onChange={onEnabledChange}
        />
      </SettingGroup>
      <section className="set-group" aria-labelledby="connect-claude-desktop">
        <header>
          <h3 id="connect-claude-desktop">Claude's desktop app</h3>
        </header>
        <ol className="list-decimal space-y-2 pl-5 text-sm text-fg-2">
          <li>
            On the Mac that runs Aether, open Terminal in the Aether folder and
            run the command below.
          </li>
          <li>Quit Claude completely (⌘Q) and open it again.</li>
          <li>
            Ask Claude: “Make detailed notes from my last Aether recording.”
          </li>
        </ol>
        <CopyLine label="Terminal command" value="make connect-claude" />
      </section>
      <section className="set-group" aria-labelledby="connect-other-apps">
        <header>
          <h3 id="connect-other-apps">Claude Code, VS Code and Codex</h3>
        </header>
        <p className="text-sm text-fg-2">
          Add an HTTP MCP server named “aether” with this address.
        </p>
        <CopyLine label="On the Mac that runs Aether" value={LOCAL_ENDPOINT} />
        {tailnet && (
          <CopyLine
            label="From your other devices on Tailscale"
            value={tailnet}
          />
        )}
      </section>
      <SettingGroup title="Aether’s own model">
        <SwitchRow
          title={"Let Aether's model read your transcripts"}
          hint={
            "Models on this Mac that use tools can list, search and read your recordings when a question needs them. Once one is read, web search stays off in that chat."
          }
          checked={agent}
          onChange={onAgentChange}
        />
      </SettingGroup>
    </>
  );
}
