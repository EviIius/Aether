import { useEffect, useRef, useState } from "react";
import { RotateCcw, RotateCw } from "lucide-react";
import { Button } from "@/components/ui/button";
import { files } from "@/lib/files";
import type { EditorProps } from "./Reader";

const TYPES: Record<string, string> = {
  png: "image/png",
  jpg: "image/jpeg",
  jpeg: "image/jpeg",
  webp: "image/webp",
  gif: "image/gif",
};

/** A picture, to look at and turn. Saving draws it turned and keeps it in its own format. */
export default function ImageView({
  ref_,
  info,
  onDirty,
  register,
}: EditorProps<null>) {
  const [turn, setTurn] = useState(0);
  const image = useRef<HTMLImageElement>(null);
  const kind =
    TYPES[info.name.split(".").pop()?.toLowerCase() ?? ""] ?? "image/png";

  useEffect(() => {
    register({
      save: async () => {
        const source = image.current;
        if (!source || turn % 4 === 0) return null;
        const quarter = ((turn % 4) + 4) % 4;
        const canvas = document.createElement("canvas");
        const sideways = quarter % 2 === 1;
        canvas.width = sideways ? source.naturalHeight : source.naturalWidth;
        canvas.height = sideways ? source.naturalWidth : source.naturalHeight;
        const context = canvas.getContext("2d");
        if (!context) return null;
        context.translate(canvas.width / 2, canvas.height / 2);
        context.rotate((quarter * Math.PI) / 2);
        context.drawImage(
          source,
          -source.naturalWidth / 2,
          -source.naturalHeight / 2,
        );
        const blob = await new Promise<Blob | null>((done) =>
          canvas.toBlob(done, kind === "image/gif" ? "image/png" : kind, 0.92),
        );
        if (!blob) return null;
        return files.put(ref_, info.version, blob);
      },
    });
    return () => register(null);
  }, [register, ref_, info.version, turn, kind]);

  return (
    <div className="image-view" data-slot="image-view">
      <div className="reader-tools" role="toolbar" aria-label="Picture">
        <Button
          size="sm"
          variant="ghost"
          onClick={() => {
            setTurn((value) => value - 1);
            onDirty(true);
          }}
        >
          <RotateCcw aria-hidden /> Turn left
        </Button>
        <Button
          size="sm"
          variant="ghost"
          onClick={() => {
            setTurn((value) => value + 1);
            onDirty(true);
          }}
        >
          <RotateCw aria-hidden /> Turn right
        </Button>
      </div>
      <div className="image-stage">
        <img
          ref={image}
          src={files.content(ref_, info.version)}
          alt={info.name}
          style={{ transform: `rotate(${turn * 90}deg)` }}
        />
      </div>
    </div>
  );
}
