/** One of the little signs a rule puts beside a cell's value: "3Arrows:2" is the third of three
 * arrows. The first of a set is its lowest. */

const RED = "#d9534a";
const AMBER = "#edb53c";
const GREEN = "#4ca464";
const GRAY = "#8a8a8a";
const BLACK = "#3d3d3d";
const PINK = "#f0a59d";
const TRAFFIC = [RED, AMBER, GREEN];

/** How far each arrow of a set is turned from pointing up. */
const TURNS: Record<string, number[]> = {
  "3": [180, 90, 0],
  "4": [180, 135, 45, 0],
  "5": [180, 135, 90, 45, 0],
};

function drawn(set: string, at: number) {
  const size = set[0];
  const last = Number(size) - 1;
  const tone = at === 0 ? RED : at === last ? GREEN : AMBER;
  if (/Arrows/.test(set))
    return (
      <path
        d="M8 1.5 14 8h-3.6v6.5H5.6V8H2z"
        fill={set.endsWith("Gray") ? GRAY : tone}
        transform={`rotate(${TURNS[size]?.[at] ?? 0} 8 8)`}
      />
    );
  if (set === "3Flags")
    return (
      <>
        <path d="M4 1.5h1.6v13H4z" fill={GRAY} />
        <path d="M5.6 2 14 5.4 5.6 9z" fill={TRAFFIC[at]} />
      </>
    );
  if (set === "3TrafficLights2")
    return (
      <>
        <rect x="1" y="1" width="14" height="14" rx="2.5" fill={BLACK} />
        <circle cx="8" cy="8" r="5" fill={TRAFFIC[at]} />
      </>
    );
  if (/TrafficLights|RedToBlack/.test(set)) {
    const tones =
      set === "4TrafficLights"
        ? [BLACK, ...TRAFFIC]
        : set === "4RedToBlack"
          ? [BLACK, GRAY, PINK, RED]
          : TRAFFIC;
    return <circle cx="8" cy="8" r="6.5" fill={tones[at]} />;
  }
  if (set === "3Signs")
    return at === 0 ? (
      <path d="M8 .8 15.2 8 8 15.2.8 8z" fill={RED} />
    ) : at === 1 ? (
      <path d="M8 1.5 15 14H1z" fill={AMBER} />
    ) : (
      <circle cx="8" cy="8" r="6.5" fill={GREEN} />
    );
  if (/Symbols/.test(set)) {
    const marks = [
      "M5 5l6 6M11 5l-6 6",
      "M8 4v4.6M8 11.2v.4",
      "M4.4 8.4 7 11l4.8-6",
    ];
    const plain = set === "3Symbols2";
    return (
      <>
        {!plain && <circle cx="8" cy="8" r="7" fill={TRAFFIC[at]} />}
        <path
          d={marks[at]}
          fill="none"
          stroke={plain ? TRAFFIC[at] : "#fff"}
          strokeWidth={plain ? 2.6 : 1.8}
          strokeLinecap="round"
          strokeLinejoin="round"
        />
      </>
    );
  }
  if (/Rating/.test(set))
    return (
      <>
        {[0, 1, 2, 3].map((n) => (
          <rect
            key={n}
            x={1.5 + n * 3.4}
            y={11 - n * 3}
            width="2.6"
            height={3.5 + n * 3}
            fill={n < at + (size === "4" ? 1 : 0) ? "#3f6fb5" : "#c9ced6"}
          />
        ))}
      </>
    );
  if (set === "5Quarters") {
    const far = [0, 90, 180, 270][at] ?? 0;
    const turn = (far * Math.PI) / 180;
    const x = 8 + 6.5 * Math.sin(turn);
    const y = 8 - 6.5 * Math.cos(turn);
    return (
      <>
        <circle
          cx="8"
          cy="8"
          r="6.5"
          fill={at === 4 ? BLACK : "#fff"}
          stroke={BLACK}
        />
        {at > 0 && at < 4 && (
          <path
            d={`M8 8V1.5A6.5 6.5 0 ${far > 180 ? 1 : 0} 1 ${x} ${y}z`}
            fill={BLACK}
          />
        )}
      </>
    );
  }
  if (set === "3Stars") {
    const star =
      "M8 1.2l2.1 4.4 4.8.6-3.5 3.3.9 4.8L8 12l-4.3 2.3.9-4.8L1.1 6.2l4.8-.6z";
    return (
      <>
        <path d={star} fill={at === 2 ? AMBER : "#fff"} stroke={AMBER} />
        {at === 1 && (
          <path
            d={star}
            fill={AMBER}
            style={{ clipPath: "inset(0 50% 0 0)" }}
          />
        )}
      </>
    );
  }
  if (set === "3Triangles")
    return at === 1 ? (
      <rect x="2" y="6.8" width="12" height="2.8" fill={AMBER} />
    ) : (
      <path
        d={at ? "M8 3l6.5 10h-13z" : "M8 13 1.5 3h13z"}
        fill={at ? GREEN : RED}
      />
    );
  if (set === "5Boxes")
    return (
      <>
        {[0, 1, 2, 3].map((n) => (
          <rect
            key={n}
            x={n % 2 ? 8.5 : 1.5}
            y={n < 2 ? 8.5 : 1.5}
            width="6"
            height="6"
            fill={n < at ? "#3f6fb5" : "#fff"}
            stroke="#3f6fb5"
          />
        ))}
      </>
    );
  return <circle cx="8" cy="8" r="6.5" fill={tone} />;
}

export function SheetIcon({ icon }: { icon: string }) {
  const [set, at] = icon.split(":");
  return (
    <svg className="sheet-icon" viewBox="0 0 16 16" aria-hidden>
      {drawn(set, Number(at))}
    </svg>
  );
}
