import { create } from "zustand";

/** A yes-or-no question before something that can't be taken back. */
export type Question = {
  title: string;
  text?: string;
  /** The button that goes ahead: a verb, never "OK". */
  confirm: string;
  /** Goes ahead with a red button (deleting, discarding). */
  danger?: boolean;
  /** What the other button says, where it does something too. */
  other?: string;
};

type Asking = Question & { key: number; answer: (yes: boolean) => void };
export const useAsking = create<{ asking: Asking | null }>(() => ({
  asking: null,
}));

let count = 0;

/** Ask in the app's own dialog (`AskHost`) and wait for the answer. A second question
 * answers the first with no. */
export function ask(question: Question): Promise<boolean> {
  useAsking.getState().asking?.answer(false);
  return new Promise((resolve) => {
    const key = ++count;
    useAsking.setState({
      asking: {
        ...question,
        key,
        answer: (yes) => {
          if (useAsking.getState().asking?.key === key)
            useAsking.setState({ asking: null });
          resolve(yes);
        },
      },
    });
  });
}
