import type { Sky } from "@/lib/brief";

const CLOUD =
  "M8.2 19.5a4.7 4.7 0 0 1-.6-9.36 6.2 6.2 0 0 1 11.9 1.5 4 4 0 0 1-.7 7.86z";
const SMALL_CLOUD =
  "M10.6 20a3.9 3.9 0 0 1-.4-7.78 5.2 5.2 0 0 1 9.95 1.3A3.3 3.3 0 0 1 19.6 20z";

/** The weather as a small drawing in two tones: the sun or moon, a cloud, and what falls
 * from it. Its parts are named for the entrance in motion.css. */
export function SkyIcon({ sky, night = false }: { sky: Sky; night?: boolean }) {
  const wet = ["rain", "storm", "sleet", "snow"].includes(sky);
  return (
    <svg className="sky" viewBox="0 0 26 26" data-sky={sky} aria-hidden>
      {(sky === "sun" || sky === "partly") &&
        (night ? (
          <path
            className="sky-moon"
            d={
              sky === "sun"
                ? "M20.6 15.7A8.4 8.4 0 0 1 10.3 5.4a8.4 8.4 0 1 0 10.3 10.3z"
                : "M13.2 10.7A6 6 0 0 1 6 3.6a6 6 0 1 0 7.2 7.1z"
            }
          />
        ) : (
          <g
            className="sky-sun"
            transform={
              sky === "partly" ? "translate(-3.6 -3.8) scale(.92)" : ""
            }
          >
            <circle cx="13" cy="13" r="4.9" />
            {Array.from({ length: 8 }, (_, n) => (
              <line
                key={n}
                x1="13"
                y1="3.4"
                x2="13"
                y2="5.4"
                transform={`rotate(${n * 45} 13 13)`}
              />
            ))}
          </g>
        ))}
      {sky === "partly" && <path className="sky-cloud" d={SMALL_CLOUD} />}
      {(sky === "cloud" || sky === "fog" || wet) && (
        <path
          className="sky-cloud"
          d={CLOUD}
          transform={
            wet || sky === "fog" ? "translate(0 -3.6)" : "translate(0 -.8)"
          }
        />
      )}
      {sky === "fog" && (
        <g className="sky-fog">
          <line x1="5" y1="19.4" x2="19" y2="19.4" />
          <line x1="8" y1="22.6" x2="22" y2="22.6" />
        </g>
      )}
      {(sky === "rain" || sky === "sleet") && (
        <g className="sky-rain">
          <line x1="8.6" y1="18.6" x2="7.5" y2="22" />
          {sky === "rain" && <line x1="13.4" y1="18.6" x2="12.3" y2="22" />}
          <line x1="18.2" y1="18.6" x2="17.1" y2="22" />
        </g>
      )}
      {(sky === "snow" || sky === "sleet") && (
        <g className="sky-snow">
          {sky === "snow" && <circle cx="8" cy="20" r="1.25" />}
          <circle cx="13" cy={sky === "snow" ? 22.4 : 21} r="1.25" />
          {sky === "snow" && <circle cx="18" cy="20" r="1.25" />}
        </g>
      )}
      {sky === "storm" && (
        <path
          className="sky-bolt"
          d="M13.9 15.6l-3.5 4.7h2.7l-.9 3.6 3.9-5.1h-2.8z"
        />
      )}
    </svg>
  );
}
