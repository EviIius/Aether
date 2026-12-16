import { useEffect, useRef, useState } from "react";
import { files, type TextModel } from "@/lib/files";
import type { EditorProps } from "./Reader";

const CODE =
  /\.(json|ya?ml|html|css|jsx?|tsx?|py|sql|sh|log|xml|toml|ini|go|rs|java|c|cpp|h|rb|swift|kt)$/i;

/** A text file to read and change: Markdown and plain text in the reading face, code in
 * the fixed-width face. */
export default function TextView({
  ref_,
  info,
  model,
  onDirty,
  register,
}: EditorProps<TextModel>) {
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
