import {
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
  type RefObject,
} from "react";
import type { Message } from "@/lib/api";
import { glideTo } from "@/lib/scroll-glide";
import { useFreshRows } from "@/stores/fresh";

/** This close to the end counts as being there. */
const NEAR = 80;
/** How much of the space over a question goes past the edge when it's at the top. */
const OVER = 10;
/** A long question shows its last lines, and leaves the answer this much of the screen. */
const FOR_THE_ANSWER = 0.6;

/** Where a conversation stands. Opened, it shows its end. What you ask glides to the top of
 * the screen and its answer grows below it, so nothing moves while you read. Once you're at
 * the end of a longer one, by the arrow or by hand, it follows along until you scroll up. */
export function useThreadScroll({
  view,
  column,
  messages,
  steps,
  pending,
  end,
  onAboveBottomChange,
  onScrollChange,
}: {
  view: RefObject<HTMLDivElement | null>;
  column: RefObject<HTMLDivElement | null>;
  messages: Message[];
  steps?: unknown;
  pending?: Message | null;
  /** For the arrow button: goes to the end. */
  end?: RefObject<(() => void) | null>;
  onAboveBottomChange: (above: boolean) => void;
  onScrollChange?: (scrolled: boolean) => void;
}) {
  const follow = useRef(true);
  /** How far down the thread the question at the top is. Null: none was put there. */
  const top = useRef<number | null>(null);
  /** The reader hasn't moved from there. */
  const kept = useRef(false);
  /** Stops the glide that's under way. */
  const glide = useRef<(() => void) | null>(null);
  const tell = useRef({ onAboveBottomChange, onScrollChange });
  useEffect(() => {
    tell.current = { onAboveBottomChange, onScrollChange };
  });

  // One set for as long as the thread is there: everything it needs is in refs.
  const [moves] = useState(() => ({
    left: () => {
      const el = view.current;
      return el ? el.scrollHeight - el.clientHeight - el.scrollTop : 0;
    },
    report: () => {
      tell.current.onAboveBottomChange(moves.left() >= NEAR);
      tell.current.onScrollChange?.((view.current?.scrollTop ?? 0) > 0);
    },
    /** Room under the last question for its answer: the thread is at least as long as it
     * takes to have the question at the top. It doesn't change while the answer grows. */
    place: () => {
      const el = view.current;
      const box = column.current;
      if (!el || !box || top.current === null || !el.clientHeight) return;
      const rows = box.querySelectorAll<HTMLElement>(".message-row-user");
      const row = rows[rows.length - 1];
      if (!row) return;
      const at = row.offsetTop;
      top.current = Math.max(
        at < 60 ? 0 : at + OVER,
        at + row.offsetHeight - (1 - FOR_THE_ANSWER) * el.clientHeight,
      );
      box.style.minHeight = `${Math.ceil(top.current + el.clientHeight)}px`;
    },
    /** After a change of size: still where the reader was. */
    settle: () => {
      const el = view.current;
      if (!el) return;
      moves.place();
      if (glide.current) return;
      if (kept.current && top.current !== null) el.scrollTop = top.current;
      if (follow.current) el.scrollTop = el.scrollHeight;
      moves.report();
    },
    stop: () => {
      glide.current?.();
      glide.current = null;
    },
    /** The last question to the top. */
    pin: (gently = true) => {
      const el = view.current;
      if (!el) return;
      moves.stop();
      follow.current = false;
      kept.current = true;
      top.current = 0;
      moves.place();
      const there = () => top.current ?? 0;
      if (!gently) {
        el.scrollTop = there();
        moves.report();
        return;
      }
      tell.current.onAboveBottomChange(false);
      let over = false;
      const stop = glideTo(el, there, () => {
        over = true;
        glide.current = null;
        moves.scrolled();
      });
      if (!over) glide.current = stop;
    },
    /** To the end, and along with it from there on. */
    toEnd: () => {
      const el = view.current;
      if (!el) return;
      moves.stop();
      let over = false;
      const stop = glideTo(
        el,
        () => el.scrollHeight - el.clientHeight,
        () => {
          over = true;
          glide.current = null;
          moves.scrolled();
        },
      );
      if (!over) glide.current = stop;
    },
    /** As it was opened: its end, without room below. */
    open: () => {
      moves.stop();
      follow.current = true;
      kept.current = false;
      top.current = null;
      if (column.current) column.current.style.minHeight = "";
      if (view.current) view.current.scrollTop = view.current.scrollHeight;
      moves.report();
    },
    scrolled: () => {
      const el = view.current;
      if (!el) return;
      if (glide.current) {
        tell.current.onScrollChange?.(el.scrollTop > 0);
        return;
      }
      const far = el.scrollHeight - el.clientHeight;
      const at = top.current;
      if (kept.current && at !== null && far < at - 1) {
        // The screen has grown (the keyboard went) and pulled the thread down with it.
        moves.settle();
        return;
      }
      kept.current = at !== null && Math.abs(el.scrollTop - at) < 2;
      // Nothing to follow while the question is at the top or its answer still fits there.
      follow.current =
        moves.left() < NEAR && !kept.current && !(at !== null && far <= at + 1);
      moves.report();
    },
  }));

  const latest = (role: Message["role"]) =>
    messages.filter((message) => message.role === role).at(-1);
  const question = pending ?? latest("user");
  const answer = pending ? undefined : latest("assistant");
  const chat = (messages[0] ?? pending)?.chat_id;
  const live = answer?.status === "streaming";
  const image = question?.kind === "image";
  const seen = useRef<{
    chat?: string;
    question?: string;
    answer?: string;
    /** The last question before the one that's on its way. */
    before?: string;
  }>({});
  useLayoutEffect(() => {
    const was = seen.current;
    const sending = was.question?.startsWith("pending-");
    seen.current = {
      chat,
      question: question?.id,
      answer: answer?.id,
      before: sending ? was.before : was.question,
    };
    const el = view.current;
    if (!el || !question) return;
    if (chat !== was.chat) {
      moves.open();
      if (live) moves.pin(false);
      return;
    }
    if (pending) {
      if (question.id !== was.question) moves.pin();
      return;
    }
    if (sending) {
      // It has arrived. Or it was refused, and the chat is what it was.
      if (question.id === was.before) moves.open();
      return;
    }
    if (question.id === was.question && answer?.id === was.answer) return;
    const fresh = useFreshRows.getState().ids;
    const here =
      follow.current ||
      (top.current !== null && el.scrollTop >= top.current - NEAR);
    if (
      (live || image) &&
      (fresh[question.id] || (answer && fresh[answer.id]) || here)
    )
      moves.pin();
  }, [chat, question, answer, live, image, pending, view, moves]);

  useEffect(() => {
    if (follow.current && !glide.current && view.current)
      view.current.scrollTop = view.current.scrollHeight;
  }, [messages, steps, pending, view]);

  useEffect(() => {
    const el = view.current;
    const box = column.current;
    if (!el || !box) return;
    // The window, the keyboard, a taller message box, or the answer past its room.
    const watch = new ResizeObserver(() => moves.settle());
    watch.observe(el);
    watch.observe(box);
    return () => {
      watch.disconnect();
      moves.stop();
    };
  }, [view, column, moves]);

  useEffect(() => {
    if (!end) return;
    end.current = moves.toEnd;
    return () => {
      end.current = null;
    };
  }, [end, moves]);

  return moves.scrolled;
}
