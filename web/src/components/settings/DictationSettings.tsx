import { useState } from "react";
import { Switch } from "@/components/ui/switch";
import {
  canRecord,
  liveWordsOn,
  setLiveWords,
  speechService,
} from "@/lib/dictation";

/** Settings › Dictation: live words are set per device, because they come from the
 * browser's own speech service. */
export function DictationSettings() {
  const [on, setOn] = useState(liveWordsOn);
  const service = !!speechService();
  return (
    <>
      <p className="text-sm text-fg-2">
        Tap the microphone beside Send to speak instead of typing. To record a
        meeting, choose Tools › Record a meeting; your Mac transcribes it like
        any recording.
      </p>
      <label className="flex items-start gap-3 text-sm">
        <Switch
          aria-label="Live words while dictating"
          checked={on}
          onCheckedChange={(value) => {
            setLiveWords(value);
            setOn(value);
          }}
        />
        <span>Live words while dictating, on this device</span>
      </label>
      <p className="text-xs text-fg-2">
        Words appear as you talk, written by this browser&apos;s speech service
        (Apple&apos;s in Safari, Google&apos;s in Chrome), so your voice goes to
        that service. Off: Aether records, and your Mac writes the words when
        you tap stop; nothing leaves your devices. Meeting recordings are always
        transcribed on your Mac.
      </p>
      <p className="text-xs text-fg-2" role="status">
        {!canRecord()
          ? "This browser can't use the microphone here. It needs Aether's https address."
          : service
            ? "This browser has a speech service."
            : "This browser has no speech service, so dictation records and your Mac writes the words."}
      </p>
    </>
  );
}
