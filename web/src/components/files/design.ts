import { useCallback } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { DESIGN, files, openFile, type SlidesModel } from "@/lib/files";

/** Whose design new presentations have, and a few slides in it. Neither, if it's Aether's own. */
export function useDesign(on = true) {
  const design = useQuery({
    queryKey: ["design"],
    queryFn: files.design,
    enabled: on,
  }).data;
  const model = useQuery({
    queryKey: ["file-model", DESIGN],
    queryFn: () => files.model<SlidesModel>(DESIGN),
    enabled: on && Boolean(design),
    staleTime: 60_000,
  }).data;
  return { design: design ?? null, model: design ? model : undefined };
}

/** Has new presentations look like this one, or as Aether makes them by itself. */
export function useSetDesign() {
  const client = useQueryClient();
  return useCallback(
    async (from?: string) => {
      try {
        const design = from ? await files.takeDesign(from) : null;
        if (!design) await files.dropDesign();
        client.setQueryData(["design"], design);
        // Presentations in chats have it too, but for those he has changed.
        void client.invalidateQueries({
          predicate: ({ queryKey: [name, ref] }) =>
            name === "file-model" && /^design$|^answer:.*:pptx$/.test(`${ref}`),
        });
        toast.success(
          design
            ? `New presentations have the design of “${design.name}” now.`
            : "New presentations have Aether’s own design again.",
          {
            id: "design",
            action: design && {
              label: "See it",
              onClick: () => void openFile(DESIGN, `${design.name}.pptx`),
            },
          },
        );
      } catch (problem) {
        toast.error(
          problem instanceof Error
            ? problem.message
            : "Couldn’t use its design.",
        );
      }
    },
    [client],
  );
}
