import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api, type BackupStatus } from "@/lib/api";
import { Button } from "@/components/ui/button";

const KEPT = "aether-backup-status";

function kept(): BackupStatus | undefined {
  try {
    const raw = localStorage.getItem(KEPT);
    return raw ? (JSON.parse(raw) as BackupStatus) : undefined;
  } catch {
    return undefined;
  }
}

export function BackupPane({
  fixture,
}: {
  fixture?: BackupStatus | "loading" | "error" | "busy";
}) {
  const fetched = useQuery({
    queryKey: ["backup"],
    queryFn: async () => {
      const status = await api<BackupStatus>("/backup");
      try {
        localStorage.setItem(KEPT, JSON.stringify(status));
      } catch {
        // A private window keeps nothing; the status still shows.
      }
      return status;
    },
    // The last status this device saw shows at once; the Mac's answer replaces it.
    placeholderData: () => (fixture ? undefined : kept()),
    enabled: !fixture,
    retry: false,
  });
  const [busy, setBusy] = useState(false),
    [error, setError] = useState("");
  const data = typeof fixture === "object" ? fixture : fetched.data;
  const pending = busy || fixture === "busy";
  const last = data
    ? `Last backup: ${
        data.last_at
          ? new Date(data.last_at).toLocaleString([], {
              dateStyle: "short",
              timeStyle: "short",
            })
          : "not yet"
      } · ${data.count} kept · ${(data.bytes / 1024 ** 2).toFixed(1)} MB`
    : "";
  return (
    <section aria-label="Database backups" className="space-y-2">
      <h3 className="font-medium">Automatic backups</h3>
      <div className="inset-group">
        <div className="inset-row">
          <div className="inset-row-text">
            <span className="inset-row-title">Daily at 03:30</span>
            {data ? (
              <span className="inset-row-hint">{last}</span>
            ) : fetched.isError || fixture === "error" ? (
              <span role="alert" className="inset-row-hint text-danger">
                Couldn't load backup status.{" "}
                <Button
                  variant="link"
                  className="h-auto p-0 text-xs"
                  onClick={() => void fetched.refetch()}
                >
                  Retry backup status
                </Button>
              </span>
            ) : (
              <span role="status" className="inset-row-hint">
                Loading backup status…
              </span>
            )}
          </div>
          <Button
            variant="outline"
            size="sm"
            disabled={pending}
            onClick={async () => {
              if (fixture) return;
              setBusy(true);
              setError("");
              try {
                const result = await api<BackupStatus>("/backup", {});
                await fetched.refetch();
                if (result.warning) setError(result.warning);
              } catch (failure) {
                setError(
                  failure instanceof Error
                    ? failure.message
                    : "Couldn't make a backup. Try again.",
                );
              } finally {
                setBusy(false);
              }
            }}
          >
            {pending ? "Backing up…" : "Back up now"}
          </Button>
        </div>
      </div>
      {(data?.warning || error) && (
        <p role="alert" className="px-1 text-sm text-warning">
          {error || data?.warning}
        </p>
      )}
      <p className="px-1 text-xs text-fg-3">
        Seven copies kept on your Mac. Attachment files are not included;
        restore instructions are in the README on your Mac.
      </p>
    </section>
  );
}
