import { useNavigate, useParams, useSearchParams } from "react-router";
import { useQuery } from "@tanstack/react-query";
import { useMediaQuery } from "@/hooks/useMediaQuery";
import { api, type Bootstrap } from "@/lib/api";
import { canRecord } from "@/lib/dictation";
import { useUI } from "@/stores/ui";
import { MeetingsPage } from "./MeetingsPage";
import { useAskMeetings } from "./useAskMeetings";

/** /meetings, and /meetings/<id>?t=<seconds> from a link: that recording, at that moment. */
export function MeetingsRoute() {
  const { meetingId } = useParams();
  const [params] = useSearchParams();
  const navigate = useNavigate();
  const docked = useMediaQuery("(max-width: 639px)");
  const ask = useAskMeetings();
  const bootstrap = useQuery({
    queryKey: ["bootstrap"],
    queryFn: () => api<Bootstrap>("/bootstrap"),
  });
  const at = Number(params.get("t") ?? NaN);
  return (
    <MeetingsPage
      docked={docked}
      onAsk={ask}
      onRecord={
        bootstrap.data?.features.transcription && canRecord()
          ? () => {
              // A new chat's message box starts it.
              useUI.getState().set({ record: true, reader: null });
              void navigate("/");
            }
          : undefined
      }
      wanted={
        meetingId
          ? { id: meetingId, at: Number.isFinite(at) ? at : undefined }
          : undefined
      }
      // The address has done its work: loading the page again doesn't open it again.
      onOpened={() => void navigate("/meetings", { replace: true })}
    />
  );
}
