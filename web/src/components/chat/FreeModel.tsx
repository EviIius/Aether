import { useState } from "react";
import { LoaderCircle } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { whatWentWrong } from "@/hooks/useTasks";
import { api } from "@/lib/api";
import type { StuckModel } from "@/lib/errors";

/** Lets go of a model that's stuck in Ollama, and goes on with what it held up. */
export function FreeModel({
  model,
  onFreed,
  children,
  ...props
}: Pick<React.ComponentProps<typeof Button>, "size" | "children"> & {
  model: StuckModel;
  onFreed: () => unknown;
}) {
  const [busy, setBusy] = useState(false);
  const free = async () => {
    setBusy(true);
    try {
      await api("/models/free", model);
      await onFreed();
    } catch (error) {
      toast.error("Couldn’t free it", { description: whatWentWrong(error) });
    } finally {
      setBusy(false);
    }
  };
  return (
    <Button {...props} disabled={busy} onClick={() => void free()}>
      {busy && <LoaderCircle data-activity="spin" />}
      {busy ? "Freeing it…" : children}
    </Button>
  );
}
