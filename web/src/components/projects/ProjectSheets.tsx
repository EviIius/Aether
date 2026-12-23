import { useState } from "react";
import { closeProject, useProjectSheet } from "@/stores/projects";
import { FilesSheet } from "./FilesSheet";
import { InstructionsSheet } from "./InstructionsSheet";
import { LookSheet } from "./LookSheet";

/** The one place a project's sheets are drawn (LiveAppShell). What was open stays drawn while
 * its sheet slides away. */
export default function ProjectSheets() {
  const { opening, key } = useProjectSheet();
  const [shown, setShown] = useState(opening);
  if (opening && opening !== shown) setShown(opening);
  if (!shown) return null;
  const sheet = { open: !!opening, onClose: closeProject };
  switch (shown.kind) {
    case "instructions":
      return <InstructionsSheet key={key} id={shown.id} {...sheet} />;
    case "files":
      return (
        <FilesSheet key={key} id={shown.id} first={shown.view} {...sheet} />
      );
    default:
      return <LookSheet key={key} opening={shown} {...sheet} />;
  }
}
