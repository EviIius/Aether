import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { ArrowUp } from "lucide-react";
import type { Message } from "@/lib/api";

/** A message of yours, open for editing where it stands: its bubble grows to the full
 * width and holds Cancel and Send. On a phone the message box steps aside meanwhile, so
 * there's one place to type (thread.css). */
export function MessageEditor({
  message,
  draft,
  onDraft,
  onCancel,
  onSend,
}: {
  message: Message;
  draft: string;
  onDraft: (text: string) => void;
  onCancel: () => void;
  /** False when it couldn't be sent: the text stays. */
  onSend: () => Promise<boolean>;
}) {
  const field = useRef<HTMLTextAreaElement>(null);
  const [sending, setSending] = useState(false);
  useLayoutEffect(() => {
    const el = field.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${el.scrollHeight}px`;
  }, [draft]);
  useEffect(() => {
    const el = field.current;
    if (!el) return;
    el.focus({ preventScroll: true });
    el.setSelectionRange(el.value.length, el.value.length);
    const show = () =>
      el.closest(".message-editor")?.scrollIntoView({ block: "nearest" });
    show();
    // A phone's keyboard comes up after the tap and takes half the page, which then lays
    // itself out again (ThemeProvider): what you edit stays in view.
    let frame = 0;
    const resized = () => {
      cancelAnimationFrame(frame);
      frame = requestAnimationFrame(() => {
        frame = requestAnimationFrame(show);
      });
    };
    visualViewport?.addEventListener("resize", resized);
    return () => {
      cancelAnimationFrame(frame);
      visualViewport?.removeEventListener("resize", resized);
    };
  }, []);
  const send = async () => {
    if (!draft.trim() || sending) return;
    setSending(true);
    if (!(await onSend())) setSending(false);
  };
  return (
    <form
      className="message-editor"
      onSubmit={(event) => {
        event.preventDefault();
        void send();
      }}
    >
      <textarea
        ref={field}
        aria-label="Edit message"
        rows={1}
        value={draft}
        onChange={(event) => onDraft(event.target.value)}
        onKeyDown={(event) => {
          if (event.key === "Escape") {
            event.preventDefault();
            event.stopPropagation();
            onCancel();
          }
          // As in the message box: Enter sends on a computer, a phone's makes a new line.
          if (
            event.key === "Enter" &&
            !event.shiftKey &&
            !event.nativeEvent.isComposing &&
            (!matchMedia("(pointer: coarse)").matches ||
              event.metaKey ||
              event.ctrlKey)
          ) {
            event.preventDefault();
            void send();
          }
        }}
      />
      {!!message.attachments?.length && (
        <p className="message-editor-note">
          Attachments aren't carried over when you edit. Ask a follow-up
          instead.
        </p>
      )}
      <div className="message-editor-keys">
        <button type="button" data-quiet onClick={onCancel}>
          Cancel
        </button>
        <button type="submit" disabled={!draft.trim() || sending}>
          Send
          <ArrowUp aria-hidden />
        </button>
      </div>
    </form>
  );
}
