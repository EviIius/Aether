import { useState, type FormEvent } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Switch } from "@/components/ui/switch";
import { api, type MemoryItem } from "@/lib/api";

function when(iso: string) {
  const date = new Date(iso);
  return Number.isNaN(date.getTime())
    ? ""
    : date.toLocaleDateString(undefined, { month: "short", day: "numeric" });
}

export function memorySource(item: MemoryItem) {
  if (item.source === "you") return "Added by you";
  const chat = item.chat_title ? `“${item.chat_title}”` : "a chat";
  return item.status === "pending" ? `Suggested in ${chat}` : `From ${chat}`;
}

export function SuggestionRow({
  item,
  busy,
  onSave,
  onDismiss,
}: {
  item: MemoryItem;
  busy: boolean;
  onSave: () => void;
  onDismiss: () => void;
}) {
  return (
    <li className="flex flex-wrap items-center gap-2 rounded-lg border border-line bg-surface-2 p-3">
      <div className="min-w-0 flex-1 basis-60">
        <p className="text-sm break-words">{item.text}</p>
        <p className="text-xs break-words text-fg-3">
          {memorySource(item)} · {when(item.updated_at)}
        </p>
      </div>
      <div className="ml-auto flex shrink-0 gap-1">
        <Button
          disabled={busy}
          aria-label={`Save “${item.text}” to your memory`}
          onClick={onSave}
        >
          Save
        </Button>
        <Button
          variant="ghost"
          disabled={busy}
          aria-label={`Don't save “${item.text}”`}
          onClick={onDismiss}
        >
          Don't save
        </Button>
      </div>
    </li>
  );
}

export function MemoryRow({
  item,
  onSave,
  onRemove,
}: {
  item: MemoryItem;
  onSave: (text: string) => Promise<boolean>;
  onRemove: () => void;
}) {
  const [draft, setDraft] = useState<string | null>(null);
  const save = async (event: FormEvent) => {
    event.preventDefault();
    if (draft === null) return;
    if (draft.trim() === item.text || (await onSave(draft))) setDraft(null);
  };
  if (draft !== null)
    return (
      <li className="rounded-lg border border-line p-3">
        <form className="flex flex-wrap items-center gap-2" onSubmit={save}>
          <Input
            aria-label="Edit memory"
            className="min-h-11 flex-1 basis-60"
            value={draft}
            maxLength={500}
            autoFocus
            onChange={(event) => setDraft(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === "Escape") {
                event.stopPropagation();
                setDraft(null);
              }
            }}
          />
          <Button type="submit" disabled={draft.trim().length < 2}>
            Save
          </Button>
          <Button type="button" variant="ghost" onClick={() => setDraft(null)}>
            Cancel
          </Button>
        </form>
      </li>
    );
  return (
    <li className="flex flex-wrap items-center gap-2 rounded-lg border border-line p-3">
      <div className="min-w-0 flex-1 basis-60">
        <p className="text-sm break-words">{item.text}</p>
        <p className="text-xs break-words text-fg-3">
          {memorySource(item)} · {when(item.updated_at)}
        </p>
      </div>
      <div className="ml-auto flex shrink-0 gap-1">
        <Button
          variant="outline"
          aria-label={`Edit “${item.text}”`}
          onClick={() => setDraft(item.text)}
        >
          Edit
        </Button>
        <Button
          variant="ghost"
          aria-label={`Remove “${item.text}”`}
          onClick={onRemove}
        >
          Remove
        </Button>
      </div>
    </li>
  );
}

export function MemoryPane({
  enabled,
  onEnabledChange,
  local,
  onLocalChange,
  preview,
}: {
  enabled: boolean;
  onEnabledChange: (value: boolean) => void;
  local: boolean;
  onLocalChange: (value: boolean) => void;
  preview?: MemoryItem[];
}) {
  const query = useQueryClient();
  const state = useQuery({
    queryKey: ["memory"],
    queryFn: () => api<MemoryItem[]>("/memory"),
    enabled: !preview,
  });
  const all = preview ?? state.data;
  const items = all?.filter((item) => item.status !== "pending");
  const waiting = all?.filter((item) => item.status === "pending") ?? [];
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const act = async (work: () => Promise<unknown>, done?: string) => {
    setBusy(true);
    try {
      await work();
      if (done) toast(done);
      return true;
    } catch (error) {
      toast.error(
        error instanceof Error && error.message
          ? error.message
          : "Something went wrong. Try again.",
      );
      return false;
    } finally {
      setBusy(false);
      void query.invalidateQueries({ queryKey: ["memory"] });
      void query.invalidateQueries({ queryKey: ["inbox"] });
    }
  };
  const add = async (event: FormEvent) => {
    event.preventDefault();
    if (await act(() => api("/memory", { text }))) setText("");
  };
  return (
    <div className="space-y-6">
      <p className="text-sm text-fg-2">
        Facts and preferences Aether keeps for every chat and routine. Add one
        here, or say “remember that…” in a chat: Aether suggests the fact, and
        it's saved only when you tap Save. Change or remove anything here.
      </p>
      <form className="flex flex-wrap gap-2" onSubmit={add}>
        <Input
          aria-label="New memory"
          placeholder="I prefer metric units"
          className="min-h-11 flex-1 basis-60"
          value={text}
          maxLength={500}
          onChange={(event) => setText(event.target.value)}
        />
        <Button type="submit" disabled={busy || text.trim().length < 2}>
          Add
        </Button>
      </form>
      {waiting.length > 0 && (
        <section className="space-y-3" aria-labelledby="memory-waiting">
          <h3 id="memory-waiting" className="font-medium">
            Waiting for you · {waiting.length}
          </h3>
          <ul className="space-y-2">
            {waiting.map((item) => (
              <SuggestionRow
                key={item.id}
                item={item}
                busy={busy}
                onSave={() =>
                  void act(
                    () => api(`/memory/${item.id}/save`, {}),
                    "Saved to your memory",
                  )
                }
                onDismiss={() =>
                  void act(
                    () => api(`/memory/${item.id}`, undefined, "DELETE"),
                    "Not saved",
                  )
                }
              />
            ))}
          </ul>
        </section>
      )}
      <section className="space-y-3" aria-labelledby="memory-items">
        <h3 id="memory-items" className="font-medium">
          Remembered{items?.length ? ` · ${items.length}` : ""}
        </h3>
        {items?.length ? (
          <ul className="space-y-2">
            {items.map((item) => (
              <MemoryRow
                key={item.id}
                item={item}
                onSave={(value) =>
                  act(
                    () => api(`/memory/${item.id}`, { text: value }, "PATCH"),
                    "Memory updated",
                  )
                }
                onRemove={() =>
                  void act(
                    () => api(`/memory/${item.id}`, undefined, "DELETE"),
                    "Memory removed",
                  )
                }
              />
            ))}
          </ul>
        ) : (
          <p className="text-sm text-fg-3">
            {state.isLoading && !preview ? "Loading…" : "Nothing yet."}
          </p>
        )}
      </section>
      <section className="space-y-3" aria-labelledby="memory-use">
        <h3 id="memory-use" className="font-medium">
          Use
        </h3>
        <label className="flex min-h-11 items-start gap-3 text-sm">
          <Switch
            className="mt-1"
            checked={enabled}
            onCheckedChange={onEnabledChange}
          />
          <span>
            Use memory in chats
            <small className="block text-xs text-fg-3">
              Off keeps your list but stops sending it to models.
            </small>
          </span>
        </label>
        <label className="flex min-h-11 items-start gap-3 text-sm">
          <Switch
            className="mt-1"
            checked={local}
            disabled={!enabled}
            onCheckedChange={onLocalChange}
          />
          <span>
            Only with models on this Mac
            <small className="block text-xs text-fg-3">
              Cloud models don't see your memory unless you turn this off.
            </small>
          </span>
        </label>
      </section>
    </div>
  );
}
