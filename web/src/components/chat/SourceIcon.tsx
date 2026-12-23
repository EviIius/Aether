import { useState } from "react";
import { AudioLines, FileText } from "lucide-react";
import type { Source } from "@/lib/api";
import { own, site } from "@/lib/source-name";

/** Whether an icon reaches into its corners: a square of colour, not a shape on nothing. */
function filled(image: HTMLImageElement) {
  try {
    const canvas = document.createElement("canvas");
    canvas.width = canvas.height = 16;
    const draw = canvas.getContext("2d", { willReadFrequently: true });
    if (!draw) return false;
    draw.drawImage(image, 0, 0, 16, 16);
    return [
      [1, 1],
      [14, 1],
      [1, 14],
      [14, 14],
    ].every(([x, y]) => draw.getImageData(x!, y!, 1, 1).data[3]! > 200);
  } catch {
    return false;
  }
}

/** Sites that have no icon, so their letter is there at once the next time. */
const without = new Set<string>();

/** A site's icon in a small white circle, so dark ones show on a dark page; its letter when
 * there is none. */
export function Favicon({ domain }: { domain: string }) {
  const [failed, setFailed] = useState(() => without.has(domain));
  const [full, setFull] = useState(false);
  const none = () => {
    without.add(domain);
    setFailed(true);
  };
  return (
    <span
      className="source-icon"
      data-letter={failed || undefined}
      data-full={full || undefined}
      data-domain={domain}
      aria-hidden="true"
    >
      {failed ? (
        site(domain)[0]?.toUpperCase()
      ) : (
        <img
          src={"/api/favicon/" + encodeURIComponent(domain)}
          alt=""
          onError={none}
          onLoad={(event) => {
            // One pixel is a site's way of having none.
            if (event.currentTarget.naturalWidth < 4) none();
            else setFull(filled(event.currentTarget));
          }}
        />
      )}
    </span>
  );
}

export function SourceIcon({ source }: { source: Source }) {
  return own(source) ? (
    <span className="source-icon" data-letter aria-hidden="true">
      {source.kind === "recording" ? <AudioLines /> : <FileText />}
    </span>
  ) : (
    <Favicon domain={source.domain} />
  );
}

/** Up to three icons, overlapping; each site or file once. */
export function SourceIcons({ sources }: { sources: Source[] }) {
  const seen = new Set<string>();
  const shown = sources.filter((source) => {
    const key =
      source.kind === "document"
        ? (source.document_id ?? source.title)
        : site(source.domain);
    if (seen.has(key)) return false;
    seen.add(key);
    return true;
  });
  return (
    <span className="source-icons" aria-hidden="true">
      {shown.slice(0, 3).map((source) => (
        <SourceIcon key={source.n} source={source} />
      ))}
    </span>
  );
}
