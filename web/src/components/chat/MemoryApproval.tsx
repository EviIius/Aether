import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Brain, Check } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { api, type AgentStep, type MemoryItem } from "@/lib/api";

const same = (a: string, b: string) =>
  a.split(/\s+/).join(" ").toLowerCase() ===
  b.split(/\s+/).join(" ").toLowerCase();

/** The facts this answer suggested that still need the user's Save. */
export function suggestions(steps: AgentStep[]) {
  return steps.filter(
    (s) =>
      s.kind === "memory" &&
      s.status === "done" &&
      s.result === "Waiting for you",
  );
}

/** `remember` is a write tool: what the model suggests is saved only when the user taps
 * Save here (or in Settings › Memory). */
export function MemoryApproval({
  steps,
  preview,
}: {
  steps: AgentStep[];
  preview?: MemoryItem[];
}) {
  const query = useQueryClient();
  const state = useQuery({
    queryKey: ["memory"],
    queryFn: () => api<MemoryItem[]>("/memory"),
    enabled: !preview,
  });
  const items = preview ?? state.data;
  const [busy, setBusy] = useState(false);
  if (!items) return null;
  const act = async (work: () => Promise<unknown>) => {
    setBusy(true);
    try {
      await work();
    } catch (error) {
      toast.error(
        error instanceof Error && error.message
          ? error.message
          : "Something went wrong. Try again.",
      );
    } finally {
      setBusy(false);
      void query.invalidateQueries({ queryKey: ["memory"] });
      void query.invalidateQueries({ queryKey: ["inbox"] });
    }
  };
  return (
    <ul className="mt-1 space-y-2" aria-label="Memory suggestions">
      {steps.map((step, index) => {
        const item = items.find((m) => same(m.text, step.detail));
        if (item?.status === "saved")
          return (
            <li
              key={index}
              data-slot="memory-suggestion"
              data-state="saved"
              className="flex min-h-9 items-center gap-2 break-words"
            >
              <Check className="size-3.5 shrink-0" aria-hidden />
              Saved to your memory: “{item.text}”
            </li>
          );
        if (!item)
          return (
            <li
              key={index}
              data-slot="memory-suggestion"
              data-state="dismissed"
              className="flex min-h-9 items-center gap-2 break-words text-fg-3"
            >
              Not saved: “{step.detail}”
            </li>
          );
        return (
          <li
            key={index}
            data-slot="memory-suggestion"
            data-state="pending"
            className="flex flex-wrap items-center gap-2 rounded-lg border border-line bg-surface-2 p-3 text-sm text-fg"
          >
            <Brain className="size-4 shrink-0 text-fg-2" aria-hidden />
            <p className="min-w-0 flex-1 basis-48 break-words">
              Save to your memory?{" "}
              <span className="text-fg-2">“{item.text}”</span>
            </p>
            <div className="ml-auto flex shrink-0 gap-1">
              <Button
                size="sm"
                className="min-h-9"
                disabled={busy}
                aria-label={`Save “${item.text}” to your memory`}
                onClick={() =>
                  void act(() => api(`/memory/${item.id}/save`, {}))
                }
              >
                Save
              </Button>
              <Button
                size="sm"
                variant="ghost"
                className="min-h-9"
                disabled={busy}
                aria-label={`Don't save “${item.text}”`}
                onClick={() =>
                  void act(() => api(`/memory/${item.id}`, undefined, "DELETE"))
                }
              >
                Don't save
              </Button>
            </div>
          </li>
        );
      })}
    </ul>
  );
}
