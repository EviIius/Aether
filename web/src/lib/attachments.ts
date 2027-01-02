import { ApiError } from "./api";
export function isImageFile(file: File): boolean {
  return (
    file.type.startsWith("image/") ||
    /\.(png|jpe?g|webp|gif|heic|heif)$/i.test(file.name)
  );
}

export function isHeifHeader(bytes: Uint8Array): boolean {
  if (bytes.length < 16) return false;
  const text = (start: number) =>
    String.fromCharCode(...bytes.slice(start, start + 4));
  if (text(4) !== "ftyp") return false;
  const size = new DataView(
    bytes.buffer,
    bytes.byteOffset,
    bytes.byteLength,
  ).getUint32(0);
  if (size < 16) return false;
  const brands = [text(8)];
  for (let i = 16; i + 4 <= Math.min(size, bytes.length); i += 4)
    brands.push(text(i));
  return (
    !brands.some((brand) => ["avif", "avis"].includes(brand)) &&
    brands.some((brand) =>
      ["heic", "heix", "hevc", "hevx", "heim", "heis", "mif1", "msf1"].includes(
        brand,
      ),
    )
  );
}

/** What a picture is by its first bytes, if it's of a kind the Mac takes as it is. */
function plainKind(bytes: Uint8Array): "jpg" | "png" | "webp" | null {
  const text = (start: number, end: number) =>
    String.fromCharCode(...bytes.slice(start, end));
  if (bytes[0] === 0xff && bytes[1] === 0xd8 && bytes[2] === 0xff) return "jpg";
  if (bytes[0] === 0x89 && text(1, 4) === "PNG") return "png";
  return text(0, 4) === "RIFF" && text(8, 12) === "WEBP" ? "webp" : null;
}

const NAMED = /\.(png|jpe?g|webp|gif|heic|heif)$/i;

/** A photo goes to the Mac whole, which keeps it that way to be edited and gives models a small
 * one (server/app/images/seen.py). Of any other kind one is drawn here. */
export async function prepareImage(file: File): Promise<File> {
  const head = new Uint8Array(await file.slice(0, 256).arrayBuffer());
  // A renamed HEIC is still HEIC. Let the Mac's bounded codec normalize it.
  if (isHeifHeader(head)) {
    const name = NAMED.test(file.name) ? file.name : file.name + ".heic";
    return new File([file], name, { type: "image/heic" });
  }
  const kind = plainKind(head);
  if (kind)
    return NAMED.test(file.name)
      ? file
      : new File([file], `${file.name}.${kind}`, { type: file.type });
  return drawnImage(file);
}

/** A small one, as this browser sees it: for kinds the Mac doesn't take, and for what it can't
 * open, which a browser sometimes can. */
export async function drawnImage(file: File): Promise<File> {
  let image: ImageBitmap;
  try {
    image = await createImageBitmap(file);
  } catch {
    throw new ApiError(
      "image_unreadable",
      "Couldn't open this image. Export it as a JPEG or PNG and try again.",
    );
  }
  const scale = Math.min(1, 2048 / Math.max(image.width, image.height));
  const canvas = document.createElement("canvas");
  canvas.width = Math.round(image.width * scale);
  canvas.height = Math.round(image.height * scale);
  const context = canvas.getContext("2d")!;
  context.drawImage(image, 0, 0, canvas.width, canvas.height);
  image.close();
  const hasAlpha = context
    .getImageData(0, 0, canvas.width, canvas.height)
    .data.some((v, i) => i % 4 === 3 && v < 255);
  const mime = hasAlpha ? "image/png" : "image/jpeg";
  const blob = await new Promise<Blob>((resolve, reject) =>
    canvas.toBlob(
      (b) => (b ? resolve(b) : reject(new Error("Cannot resize image"))),
      mime,
      0.9,
    ),
  );
  return new File(
    [blob],
    file.name.replace(/\.[^.]+$/, "") + (hasAlpha ? ".png" : ".jpg"),
    { type: mime },
  );
}

/** Browser transport progress; audio bytes are never read into JS memory. */
export function uploadWithProgress<T = import("./api").Attachment>(
  file: File,
  onProgress: (percent: number) => void,
  signal: AbortSignal,
  url = "/api/attachments",
): Promise<T> {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    const abort = () => xhr.abort();
    const done = () => signal.removeEventListener("abort", abort);
    xhr.open("POST", url);
    xhr.upload.onprogress = (event) => {
      if (event.lengthComputable)
        onProgress(Math.round((event.loaded / event.total) * 100));
    };
    xhr.onload = () => {
      done();
      try {
        const data = JSON.parse(xhr.responseText);
        if (xhr.status >= 200 && xhr.status < 300) resolve(data);
        else
          reject(
            new ApiError(
              data.error?.code ?? "http_error",
              data.error?.message ?? "Upload didn't finish",
            ),
          );
      } catch {
        reject(new Error("Upload didn't finish"));
      }
    };
    xhr.onerror = () => {
      done();
      reject(new Error("Upload didn't finish"));
    };
    xhr.onabort = () => {
      done();
      reject(new DOMException("Upload cancelled", "AbortError"));
    };
    signal.addEventListener("abort", abort, { once: true });
    if (signal.aborted) {
      done();
      reject(new DOMException("Upload cancelled", "AbortError"));
      return;
    }
    const form = new FormData();
    form.append("file", file);
    xhr.send(form);
  });
}
