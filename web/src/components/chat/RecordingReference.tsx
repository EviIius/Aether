import { AudioLines } from "lucide-react";
import { Link } from "react-router";
import type { Message } from "@/lib/api";

/** "42 min", "1 h 5 min" */
export function length(seconds?: number | null): string {
  if (!seconds) return "";
  const minutes = Math.max(1, Math.round(seconds / 60));
  return minutes < 60
    ? `${minutes} min`
    : `${Math.floor(minutes / 60)} h${minutes % 60 ? ` ${minutes % 60} min` : ""}`;
}

/** The recording a meeting-notes request carries (its transcript goes to the model). */
export function RecordingReference({ message }: { message: Message }) {
  if (!message.transcript_of) return null;
  const recording = message.recording;
  const title = recording
    ? recording.filename.replace(/\.[^./]+$/, "")
    : "A recording that's no longer in Aether";
  const time = length(recording?.duration_seconds);
  return (
    <div data-slot="carried-recording" className="carried-recording">
      <span className="carried-recording-icon" aria-hidden>
        <AudioLines />
      </span>
      <span className="carried-recording-text">
        <span className="carried-recording-label">Meeting notes from</span>
        {recording?.chat_id ? (
          <Link
            to={"/c/" + recording.chat_id}
            className="carried-recording-title hover:underline"
          >
            {title}
          </Link>
        ) : (
          <span className="carried-recording-title">{title}</span>
        )}
      </span>
      {time && <span className="carried-recording-time">{time}</span>}
    </div>
  );
}
