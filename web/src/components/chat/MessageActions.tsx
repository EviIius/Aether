import {
  Copy,
  RotateCcw,
  ChevronLeft,
  ChevronRight,
  Pencil,
} from "lucide-react";
import { useCopyFeedback } from "@/hooks/useCopyFeedback";
import { CopyFeedback } from "./CopyFeedback";
import { IconButton } from "@/components/app/IconButton";
import type { Message, Model } from "@/lib/api";
import { siblings } from "@/lib/tree";
import { MoreActions } from "./MoreActions";
export function MessageActions({
  message,
  messages,
  onEdit,
  onRegenerate,
  onBranch,
  onRegenerateWith,
  hideRegenerate = false,
}: {
  hideRegenerate?: boolean;
  onRegenerateWith?: (model: Model) => void;
  message: Message;
  messages: Message[];
  onEdit: () => void;
  onRegenerate: () => void;
  onBranch: (id: string) => void;
}) {
  const feedback = useCopyFeedback();
  const branches = siblings(messages, message),
    index = branches.findIndex((m) => m.id === message.id);
  return (
    <div className="message-tools">
      <IconButton
        label="Copy message"
        onClick={() =>
          void feedback.copy(
            message.role === "assistant"
              ? message.content.replace(/\[\d+\]/g, "")
              : message.content,
          )
        }
      >
        {!feedback.copied && <Copy />}
        <CopyFeedback {...feedback} />
      </IconButton>
      {message.role === "user" ? (
        message.kind !== "image" && (
          <IconButton label="Edit message" onClick={onEdit}>
            <Pencil />
          </IconButton>
        )
      ) : (
        <>
          {!hideRegenerate && (
            <IconButton label="Regenerate answer" onClick={onRegenerate}>
              <RotateCcw />
            </IconButton>
          )}
          <MoreActions message={message} onRegenerateWith={onRegenerateWith} />
        </>
      )}
      {branches.length > 1 && (
        <>
          <IconButton
            label="Previous branch"
            disabled={index === 0}
            onClick={() => onBranch(branches[index - 1]!.id)}
          >
            <ChevronLeft />
          </IconButton>
          <span className="message-branch">
            {index + 1} / {branches.length}
          </span>
          <IconButton
            label="Next branch"
            disabled={index === branches.length - 1}
            onClick={() => onBranch(branches[index + 1]!.id)}
          >
            <ChevronRight />
          </IconButton>
        </>
      )}
    </div>
  );
}
