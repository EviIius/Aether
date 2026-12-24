import { api, type Model } from "@/lib/api";
import { startsIn } from "@/lib/composer-drafts";

/** The model reads the chat while someone begins to type or to talk in it, so that its answer
 * begins sooner (server: runs/ahead.py). Whatever goes wrong with that is no concern of his:
 * the model reads it all then with his message. */
export function useReadAhead({
  chatId,
  owner,
  current,
  running,
  library,
  web,
  draftOverridden,
  draftPrompt,
}: {
  chatId?: string;
  /** Whose message box it is (lib/composer-drafts.ts). */
  owner: string;
  current?: Model;
  running: boolean;
  library: boolean;
  /** What a new chat starts with. */
  web: boolean;
  draftOverridden: boolean;
  draftPrompt: string | null;
}) {
  return async (spoken = false) => {
    // A Library chat reads what it finds for the question, and that comes first.
    if (!current || running || library) return false;
    const { connection_id, model_id } = current;
    const begun = {
      ...startsIn(owner),
      connection_id,
      model_id,
      web_enabled: web,
      ...(draftOverridden
        ? { preset_id: null, system_prompt: draftPrompt }
        : {}),
    };
    const { reading } = await api<{ reading: boolean }>("/chats/ahead", {
      ...(chatId ? { chat_id: chatId } : begun),
      spoken,
    }).catch(() => ({ reading: false }));
    return reading;
  };
}
