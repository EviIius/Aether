import { create } from "zustand";
/** How long a row that hasn't been drawn yet stays new: its chat may still be on its way over
 * a slow connection. Once it's drawn, it clears itself (`useFreshRow`). */
const WAITS = 4000;
/** Presentation only: IDs originate from this session's send/edit/regenerate. */
export const useFreshRows = create<{
  ids: Record<string, true>;
  add: (id: string) => void;
  clear: (id: string) => void;
}>((set) => ({
  ids: {},
  add: (id) => {
    set((state) => ({ ids: { ...state.ids, [id]: true } }));
    setTimeout(() => useFreshRows.getState().clear(id), WAITS);
  },
  clear: (id) =>
    set((state) => {
      const ids = { ...state.ids };
      delete ids[id];
      return { ids };
    }),
}));
