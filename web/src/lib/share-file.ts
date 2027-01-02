/* Handing a file to the phone: its own sheet has "Save Image", "Save to Files", AirDrop and the
   apps to send it with. */

/** Whether this device has such a sheet and it takes files of this kind. */
export function sharesFiles(type: string) {
  if (!window.matchMedia("(pointer: coarse)").matches) return false;
  try {
    const like = new File(["x"], `x.${type.split("/").pop()}`, { type });
    return !!navigator.canShare?.({ files: [like] });
  } catch {
    return false; // Some browsers refuse the question itself.
  }
}

const ready = new Map<string, Promise<File>>();

/** Gets a file ahead, from the moment a finger is on the button. */
export function fetchFile(url: string, name: string) {
  const there = ready.get(url);
  if (there) return there;
  const file = fetch(url)
    .then((response) => {
      if (!response.ok) throw new Error("Couldn't get the file.");
      return response.blob();
    })
    .then((blob) => new File([blob], name, { type: blob.type }));
  ready.clear(); // One at a time: a photo is several megabytes.
  ready.set(url, file);
  file.catch(() => ready.delete(url));
  return file;
}

/** Opens the sheet. A phone only lets that happen right after a tap: when the file took longer
 * than that, it's "again". */
export async function shareFile(url: string, name: string) {
  const file = await fetchFile(url, name);
  try {
    await navigator.share({ files: [file] });
    return "done";
  } catch (error) {
    const why = error instanceof DOMException ? error.name : "";
    if (why === "AbortError") return "done"; // He closed it.
    if (why === "NotAllowedError") return "again";
    throw error;
  }
}
