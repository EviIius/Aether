import { toast } from "sonner";
import { ApiError } from "@/lib/api";
import { isPhoto, type Photos, type Size } from "./photos";

/** Takes in the pictures that were chosen, pasted or dropped, one after the other, and has each put
 * somewhere at once (`put`). If the server can't take one after all, it's taken out again (`lost`).
 * What went wrong is said. */
export async function putPictures(
  photos: Photos,
  chosen: File[],
  {
    where,
    put,
    lost,
  }: {
    /** "into a document", "on a slide" */
    where: string;
    put: (name: string, size: Size) => void;
    lost: (name: string) => void;
  },
) {
  const wrong = (error: unknown) =>
    toast.error(
      error instanceof ApiError
        ? error.message
        : "That picture couldn’t be added.",
    );
  const pictures = chosen.filter(isPhoto);
  if (chosen.length && !pictures.length)
    toast.error(`Only pictures can be put ${where}.`);
  for (const file of pictures)
    try {
      const { name, size } = await photos.add(file, (name, error) => {
        wrong(error);
        lost(name);
      });
      put(name, size);
    } catch (error) {
      wrong(error);
    }
}
