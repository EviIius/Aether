import {
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
  type MouseEvent,
} from "react";
import { RotateCcw, RotateCw } from "lucide-react";
import { Button } from "@/components/ui/button";
import { files } from "@/lib/files";
import { Pill } from "./Pill";
import type { EditorProps } from "./views";
import { near, useSize, Zoom, type Spot } from "./zoom";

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
  const stage = useRef<HTMLDivElement>(null);
  const desk = useRef<HTMLDivElement>(null);
  const [room, setRoom] = useState({ width: 0, height: 0 });
  const [own, setOwn] = useState({ width: 0, height: 0 });
  const [zoom, setZoom] = useState<number>();
  useLayoutEffect(() => {
    const element = stage.current;
    if (!element) return;
    const measure = () =>
      setRoom({ width: element.clientWidth, height: element.clientHeight });
    const observer = new ResizeObserver(measure);
    observer.observe(element);
    measure();
    return () => observer.disconnect();
  }, []);
  const sideways = turn % 2 !== 0;
  const wide = (sideways ? own.height : own.width) || 1;
  const high = (sideways ? own.width : own.height) || 1;
  // The whole of it, but no larger than it is.
  const fit = Math.max(
    0.01,
    Math.min(1, (room.width - 24) / wide, (room.height - 24) / high),
  );
  const scale = zoom ?? fit;
  const narrow = room.width < 720;
  const size = useSize(
    stage,
    scale,
    (value) => setZoom(near(value, fit) ? undefined : value),
    desk,
    {
      least: Math.min(0.1, fit),
      most: Math.max(4, fit * 4),
      rest: narrow ? fit : 0,
    },
  );
  /** A double tap goes near, and back. */
  const tap = useRef({ time: 0, touch: false });
  const nearer = (event: MouseEvent) => {
    const { left, top } = stage.current!.getBoundingClientRect();
    const at: Spot = [event.clientX - left, event.clientY - top];
    size.to(zoom === undefined ? Math.max(1, fit * 2.5) : fit, at);
  };
  const kind =
    TYPES[info.name.split(".").pop()?.toLowerCase() ?? ""] ?? "image/png";

  useEffect(() => {
    register({
      save: async ({ version }) => {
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
        return files.put(ref_, version, blob);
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
      <div className="image-room">
        <div
          ref={stage}
          className="image-stage"
          onDoubleClick={(event) => {
            if (!tap.current.touch) nearer(event);
          }}
          onPointerUp={(event) => {
            const touch = event.pointerType === "touch";
            const again = event.timeStamp - tap.current.time < 300;
            tap.current = { touch, time: again ? 0 : event.timeStamp };
            if (touch && again) nearer(event);
          }}
        >
          <div
            ref={desk}
            className="image-desk"
            style={{ width: wide * scale, height: high * scale }}
          >
            <img
              ref={image}
              src={files.content(ref_, info.version)}
              alt={info.name}
              style={{
                width: own.width * scale,
                height: own.height * scale,
                transform: `translate(-50%, -50%) rotate(${turn * 90}deg)`,
              }}
              onLoad={({ currentTarget: { naturalWidth, naturalHeight } }) =>
                setOwn({ width: naturalWidth, height: naturalHeight })
              }
            />
          </div>
        </div>
        {own.width > 0 && (!narrow || zoom !== undefined) && (
          <Pill>
            <Zoom
              zoom={scale}
              size={size}
              usual={fit}
              back={zoom === undefined ? "Show at full size" : "Show all of it"}
              onBack={() => size.to(zoom === undefined ? 1 : fit)}
            />
          </Pill>
        )}
      </div>
    </div>
  );
}
