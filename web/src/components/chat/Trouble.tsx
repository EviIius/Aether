import { TriangleAlert } from "lucide-react";
import { Button } from "@/components/ui/button";
import { messageError, stuckModel } from "@/lib/errors";
import type { Bootstrap, Message, Model } from "@/lib/api";
import { FreeModel } from "./FreeModel";

/** Why an answer stopped, and what can be done about it. */
export function Trouble({
  message,
  models,
  connections,
  onRetry,
  onSettings,
  onNew,
  onChatSettings,
}: {
  message: Message;
  models: Model[];
  connections: Bootstrap["connections"];
  onRetry: () => void;
  onSettings?: (section: string) => void;
  onNew?: () => void;
  onChatSettings?: () => void;
}) {
  const code = message.error?.code;
  const stuck = stuckModel(message);
  const settings = (section: string, label: string) => (
    <Button variant="outline" onClick={() => onSettings?.(section)}>
      {label}
    </Button>
  );
  return (
    <div role="alert" className="mt-4 rounded-lg border border-line p-4">
      <p className="flex items-start gap-2 text-sm text-danger">
        <TriangleAlert className="size-4 shrink-0" />
        {messageError(message, models, connections)}
      </p>
      <div className="mt-3 flex flex-wrap gap-2">
        {stuck && (
          <FreeModel model={stuck} onFreed={onRetry}>
            Free it and try again
          </FreeModel>
        )}
        {code !== "context_overflow" && code !== "model_not_found" && (
          <Button variant="outline" onClick={onRetry}>
            Retry
          </Button>
        )}
        {code === "runtime_unreachable" &&
          settings("Connections", "Open settings")}
        {code === "model_not_found" && settings("Models", "Choose model")}
        {code === "model_load_failed" && settings("Models", "Models")}
        {code === "context_overflow" && (
          <>
            <Button variant="outline" onClick={onNew}>
              Start new chat
            </Button>
            <Button variant="outline" onClick={onChatSettings}>
              Chat controls
            </Button>
          </>
        )}
      </div>
    </div>
  );
}
