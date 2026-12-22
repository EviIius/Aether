import { useState } from "react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";

export function OllamaSearchKey({
  hasKey,
  onSave,
  onRemove,
}: {
  hasKey: boolean;
  onSave: (key: string) => Promise<boolean>;
  onRemove: () => Promise<boolean>;
}) {
  const [key, setKey] = useState("");
  const [saving, setSaving] = useState(false);
  return (
    <div className="search-service-more search-service-key">
      <p>
        Search uses your free Ollama account. Your chat model runs on this Mac.
        Usage limits apply.{" "}
        <a
          href="https://ollama.com/settings/keys"
          target="_blank"
          rel="noopener noreferrer"
        >
          Create an Ollama API key
        </a>
      </p>
      <label>
        Ollama search API key {hasKey ? "· Key saved" : ""}
        <Input
          type="password"
          autoComplete="off"
          value={key}
          onChange={(e) => setKey(e.target.value)}
        />
      </label>
      <div className="flex flex-wrap gap-2">
        <Button
          variant="outline"
          size="sm"
          disabled={saving || !key.trim()}
          onClick={async () => {
            setSaving(true);
            try {
              if (await onSave(key.trim())) setKey("");
            } finally {
              setSaving(false);
            }
          }}
        >
          Save Ollama key
        </Button>
        <Button
          variant="ghost"
          size="sm"
          disabled={saving || !hasKey}
          onClick={async () => {
            setSaving(true);
            try {
              await onRemove();
            } finally {
              setSaving(false);
            }
          }}
        >
          Remove Ollama key
        </Button>
      </div>
    </div>
  );
}
