import { Fragment, useEffect, useRef, useState } from "react";
import { Piece } from "@/components/chat/FileDrafts";
import { files, type TextModel } from "@/lib/files";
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

  useEffect(() => {
    register({
      save: async () =>
        latest.current === model.text
          ? null
          : files.edit(ref_, model.version, { text: latest.current }),
    });
    return () => register(null);
  }, [register, ref_, model]);

  return (
    <textarea
      ref={field}
      className="text-editor"
      data-code={code || undefined}
      aria-label={`${info.name}, editable`}
      value={text}
      spellCheck={!code}
      onChange={(event) => {
        setText(event.target.value);
        onDirty(event.target.value !== model.text);
      }}
    />
  );
}
