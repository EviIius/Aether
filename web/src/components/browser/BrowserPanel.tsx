import { useUI } from "@/stores/ui";
import { SidePanel } from "@/components/app/SidePanel";
import { BrowserBody } from "./BrowserSheet";

/** Aether's browser beside the chat on a computer. On a phone or a narrow window the
 * browser opens as a sheet instead (BrowserSheet). */
export default function BrowserPanel({
  closing = false,
}: {
  /** Playing its way out: the app unmounts it when the animation ends. */
  closing?: boolean;
}) {
  const set = useUI((ui) => ui.set);
  return (
    <SidePanel
      label="Aether's browser"
      title="Aether's browser"
      closeLabel="Close the browser panel"
      resizeLabel="Resize the browser panel"
      onClose={() => set({ browser: false })}
      widthKey="aether-browser-panel-w"
      closing={closing}
      slot="browser-panel"
    >
      <BrowserBody layout="panel" closing={closing} />
    </SidePanel>
  );
}
