import { create } from "zustand";
import type { SamplingDraft } from "@/components/settings/SamplingFields";
export type ControlDraft = {
  values: SamplingDraft;
  defaultValues?: SamplingDraft;
  prompt: string;
  useDefault: boolean;
  reasoning: string;
  context: string;
  preset: string;
};
/** What Chat controls show that isn't saved yet: a value still to be fixed, or a save
 * that failed. Kept so closing the panel or changing chats doesn't lose it. */
export type SavedControlDraft = {
  draft: ControlDraft;
  saved: ControlDraft;
  sourceReasoning: string;
  /** Needs a person: marked on the toolbar button. A save on its way doesn't. */
  stuck: boolean;
};
export function controlsKey(
  chat?: string,
  connection?: string,
  model?: string,
  defaultsOnly = false,
) {
  return `${defaultsOnly ? "defaults" : (chat ?? "new")}:${connection}:${model}`;
}
export const useControlDrafts = create<{
  drafts: Record<string, SavedControlDraft>;
  keep: (key: string, value?: SavedControlDraft) => void;
}>((set) => ({
  drafts: {},
  keep: (key, value) =>
    set((state) => {
      if (!value && !state.drafts[key]) return state;
      const drafts = { ...state.drafts };
      if (value) drafts[key] = value;
      else delete drafts[key];
      return { drafts };
    }),
}));
