import { useEffect, useRef, useState } from "react";
import { MoveHorizontal } from "lucide-react";

/** A source once it can be drawn, and until then the one before it. */
function useDrawn(src: string) {
  const [drawn, setDrawn] = useState(src);
  useEffect(() => {
    if (src === drawn) return;
    const image = new Image();
    const there = () => setDrawn(src);
    image.onload = there;
    image.onerror = there;
    image.src = src;
    return () => {
      image.onload = image.onerror = null;
    };
  }, [src, drawn]);
  return drawn;
}

/** A picture after its steps, and how it was: laid over each other with a line to pull where
 * everything is in its place, or one and then the other where it was cropped or turned. */
export function Compare({
  after,
  before,
  width,
  height,
  still,
  clear,
  working,
  name,
  onOpen,
}: {
  after: string;
  /** Nothing where there's nothing to compare it with any more. */
  before?: string;
  width: number;
  height: number;
  still: boolean;
  /** It has see-through parts: squares stand for them. */
  clear: boolean;
  /** Another one is being made. */
  working: boolean;
  name: string;
  onOpen: () => void;
}) {
  const now = useDrawn(after);
  const [layers, setLayers] = useState([now]);
  if (layers.at(-1) !== now) setLayers([layers.at(-1)!, now]);
  const [on, setOn] = useState(false);
  const [there, setThere] = useState(false); // How it was has been asked for, and is drawn.
  const [asked, setAsked] = useState(false);
  const [at, setAt] = useState(50);
  const [pulled, setPulled] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  const comparing = on && there;
  const pull = (x: number) => {
    const { left, width: wide } = box.current!.getBoundingClientRect();
    setAt(Math.round(Math.min(100, Math.max(0, ((x - left) / wide) * 100))));
  };
  return (
    <figure
      className="look"
      data-clear={clear || undefined}
      data-working={working || undefined}
      aria-busy={working}
    >
      <div
        ref={box}
        className="look-box"
        style={
          {
            aspectRatio: `${width} / ${height}`,
            "--ratio": width / height,
            "--at": at,
          } as React.CSSProperties
        }
        data-pulled={pulled || undefined}
        data-comparing={(comparing && still) || undefined}
        onPointerDown={(event) => {
          if (!comparing || !still || event.button) return;
          event.currentTarget.setPointerCapture(event.pointerId);
          setPulled(true);
          pull(event.clientX);
        }}
        onPointerMove={(event) => pulled && pull(event.clientX)}
        onPointerUp={() => setPulled(false)}
        onPointerCancel={() => setPulled(false)}
      >
        <button
          type="button"
          className="look-open"
          aria-label={`Open ${name}`}
          disabled={comparing && still}
          onClick={onOpen}
        >
          {layers.map((src, index) => (
            <img
              key={src}
              src={src}
              alt=""
              draggable={false}
              data-over={index > 0 || undefined}
              onAnimationEnd={() => index > 0 && setLayers([src])}
            />
          ))}
        </button>
        {asked && before && (
          <div
            className="look-was"
            data-still={still || undefined}
            data-on={comparing || undefined}
            aria-hidden
          >
            <img
              src={before}
              alt=""
              draggable={false}
              onLoad={() => setThere(true)}
            />
          </div>
        )}
        {asked && before && still && (
          <div
            className="look-line"
            data-on={comparing || undefined}
            role="slider"
            tabIndex={comparing ? 0 : -1}
            aria-label={`How much of ${name} is shown as it was`}
            aria-valuemin={0}
            aria-valuemax={100}
            aria-valuenow={at}
            aria-hidden={!comparing}
            onKeyDown={(event) => {
              const by = { ArrowLeft: -5, ArrowRight: 5 }[event.key];
              const to = { Home: 0, End: 100 }[event.key];
              if (by === undefined && to === undefined) return;
              event.preventDefault();
              setAt(to ?? Math.min(100, Math.max(0, at + by!)));
            }}
          >
            <span>
              <MoveHorizontal aria-hidden />
            </span>
          </div>
        )}
        {comparing && (
          <>
            <small className="look-tag">Before</small>
            {still && <small className="look-tag">After</small>}
          </>
        )}
        {before && (
          <button
            type="button"
            className="look-compare"
            aria-pressed={on}
            // It's on its way by the time the button is let go.
            onPointerEnter={() => setAsked(true)}
            onPointerDown={(event) => event.stopPropagation()}
            onClick={() => {
              setAsked(true);
              setOn(!on);
            }}
          >
            Compare
          </button>
        )}
      </div>
    </figure>
  );
}
