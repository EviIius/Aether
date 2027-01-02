import { useEffect, useMemo, useState } from "react";
import type { SheetModel } from "@/lib/files";
import { fontStack } from "./fonts";
import { forget } from "./sheet";

/** A CSV has no letters of its own. */
export const PLAIN = { font: "Geist", size: 10 };

/** Counts up when the fonts of a workbook are there: words are measured with them. */
export function useSheetFonts(model: SheetModel) {
  const [ready, setReady] = useState(0);
  const names = useMemo(() => {
    const fonts = model.styles.map((look) => look.font ?? "");
    const all = new Set([(model.plain ?? PLAIN).font, ...fonts]);
    return [...all].filter(Boolean).sort().join("|");
  }, [model]);
  useEffect(() => {
    let here = true;
    void Promise.allSettled(
      names
        .split("|")
        .map((name) => document.fonts.load(`14px ${fontStack(name)}`)),
    ).then((loaded) => {
      if (
        !here ||
        !loaded.some((one) => one.status === "fulfilled" && one.value.length)
      )
        return;
      forget();
      setReady((n) => n + 1);
    });
    return () => {
      here = false;
    };
  }, [names]);
  return ready;
}
