import { api, type Model } from "./api";

/** Both image refusals for an unqualified loaded model end with this phrase. */
const BLOCKED = "eject other chat or unknown models";

export function blockedByLoadedModel(error?: string | null) {
  return !!error?.includes(BLOCKED);
}

/**
 * Unload every loaded chat model so an image job can use the memory. The person
 * chose this from the failed image, so it's the explicit choice the image guard asks
 * for; the next chat loads its model again.
 */
export async function unloadChatModels(): Promise<string[]> {
  const models = await api<Model[]>("/models?refresh=true");
  const loaded = models.filter((model) => model.loaded && model.chat_capable);
  for (const model of loaded)
    await api("/models/unload", {
      connection_id: model.connection_id,
      model_id: model.model_id,
    });
  return loaded.map((model) => model.display_name);
}
