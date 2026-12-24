import {
  Fragment,
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
  type RefObject,
} from "react";
import { Piece } from "@/components/chat/FileDrafts";
import { useReducedMotion } from "@/hooks/useReducedMotion";
import { files, type TextModel } from "@/lib/files";
import { places } from "./find";
import { bring, useFind } from "./FindBar";
import { Pill } from "./Pill";
import type { EditorProps } from "./views";
import { useLookedAt, type Marks } from "./marks";
import { useKeptPlace } from "./place";

const CODE =
  /\.(json|ya?ml|html|css|jsx?|tsx?|py|sql|sh|log|xml|toml|ini|go|rs|java|c|cpp|h|rb|swift|kt)$/i;

/** A text file to read and change: Markdown and plain text in the reading face, code in
 * the fixed-width face. */
export default function TextView(props: EditorProps<TextModel>) {
  return props.marks ? (
    <MarkedText {...props} marks={props.marks} />
  ) : (
    <Editor {...props} />
  );
}

/** Its lines with what goes and what comes. */
function MarkedText({
  ref_,
  info,
  model,
  marks,
}: EditorProps<TextModel> & { marks: Marks }) {
  const page = useRef<HTMLDivElement>(null);
  useKeptPlace(page, ref_);
  useLookedAt(page, marks);
  const { marks: changed = [], gone = [] } = marks.preview;
  const ghosts = (side: "after" | "before", id: string) =>
    gone
      .filter((one) => one[side] === id)
      .map((one, index) => (
        <p key={`${side}-${index}`} data-mark="gone" data-change={one.change}>
          <del>{one.text}</del>
        </p>
      ));
  return (
    <div
      ref={page}
      className="text-editor text-marked"
      data-code={CODE.test(info.name) || undefined}
      role="document"
      aria-label={`${info.name} with the changes`}
      tabIndex={0}
    >
      {model.text.split("\n").map((line, index) => {
        const id = `l${index}`;
        const mark = changed.find((one) => one.id === id);
        return (
          <Fragment key={id}>
            {ghosts("before", id)}
            <p
              data-id={id}
              data-mark={mark ? (mark.new ? "new" : "changed") : undefined}
              data-change={mark?.changes.join(" ")}
            >
              {mark?.pieces.length
                ? mark.pieces.map((piece, at) => (
                    <Piece key={at} piece={piece} />
                  ))
                : line || " "}
            </p>
            {ghosts("after", id)}
          </Fragment>
        );
      })}
    </div>
  );
}

function Editor({
  ref_,
  info,
  model,
  onDirty,
  register,
}: EditorProps<TextModel>) {
  const field = useRef<HTMLTextAreaElement>(null);
  useKeptPlace(field, ref_, field);
  const [text, setText] = useState(model.text);
  const latest = useRef(text);
  latest.current = text;
  const code = CODE.test(info.name);

  const [shown, setShown] = useState<Shown | null>(null);
  const known = useRef<Shown | null>(null);
  const finding = useFind({
    look: (words, again) => {
      const all = places(text, words);
      const old = known.current;
      const from = old?.all[old.at]?.[0] ?? field.current?.selectionStart ?? 0;
      const later = all.findIndex(([start]) => start >= from);
      const at = all.length ? Math.max(0, later) : -1;
      known.current = all.length ? { all, at } : null;
      if (again || !all.length) setShown(known.current);
      return { at, all: all.length };
    },
    show: (at) => {
      if (known.current) setShown((known.current = { ...known.current, at }));
    },
    leave: (done) => {
      const own = known.current?.all[known.current.at];
      known.current = null;
      setShown(null);
      if (!done || !own || matchMedia("(pointer: coarse)").matches) return;
      field.current?.focus({ preventScroll: true });
      field.current?.setSelectionRange(...own);
    },
  });

  useEffect(() => {
    register({
      save: async ({ version, base, over }) =>
        latest.current === model.text && version === model.version
          ? null
          : files.edit(ref_, version, { text: latest.current, base, over }),
    });
    return () => register(null);
  }, [register, ref_, model]);

  return (
    <div className="text-view">
      {finding.bar}
      <div className="text-stage">
        {shown && <Found text={text} shown={shown} code={code} field={field} />}
        <textarea
          ref={field}
          className="text-editor"
          data-code={code || undefined}
          data-finding={!!shown || undefined}
          aria-label={`${info.name}, editable`}
          value={text}
          spellCheck={!code}
          onChange={(event) => {
            setText(event.target.value);
            onDirty(event.target.value !== model.text);
            finding.again();
          }}
        />
        <Pill onFind={finding.open} />
      </div>
    </div>
  );
}

type Shown = { all: [from: number, to: number][]; at: number };
/** So many places are marked at once. */
const MARKED = 2000;

/** A field can't mark words in it: they're marked on a sheet under it, with the same words at the
 * same places. */
function Found({
  text,
  shown: { all, at },
  code,
  field,
}: {
  text: string;
  shown: Shown;
  code: boolean;
  field: RefObject<HTMLTextAreaElement | null>;
}) {
  const sheet = useRef<HTMLDivElement>(null);
  const still = useReducedMotion();
  const looked = useRef(false);
  useLayoutEffect(() => {
    const [own, over] = [sheet.current, field.current];
    if (!own || !over) return;
    const follow = () => {
      own.style.width = `${over.clientWidth}px`;
      own.scrollTop = over.scrollTop;
    };
    follow();
    over.addEventListener("scroll", follow, { passive: true });
    const observer = new ResizeObserver(follow);
    observer.observe(over);
    return () => {
      over.removeEventListener("scroll", follow);
      observer.disconnect();
    };
  }, [field, text]);
  useLayoutEffect(() => {
    const mark = sheet.current?.querySelector("[data-here]");
    if (mark && field.current)
      bring(
        field.current,
        mark.getBoundingClientRect(),
        still || !looked.current,
      );
    looked.current = true;
  }, [field, still, at, all]);
  const from = Math.max(0, at - MARKED / 2);
  let last = 0;
  return (
    <div
      ref={sheet}
      className="text-editor text-found"
      data-code={code || undefined}
      aria-hidden
    >
      {all.slice(from, from + MARKED).map(([start, end], n) => {
        const before = text.slice(last, start);
        last = end;
        return (
          <Fragment key={start}>
            {before}
            <mark data-here={from + n === at || undefined}>
              {text.slice(start, end)}
            </mark>
          </Fragment>
        );
      })}
      {text.slice(last)}{" "}
    </div>
  );
}
