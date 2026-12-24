import {
  FileSpreadsheet,
  FileText,
  FileType2,
  Image as ImageIcon,
  Presentation,
} from "lucide-react";

/** What a file is, in a word and an icon. Its colour is in premium.css (`.files-icon`). */
export const KINDS = {
  word: { label: "Document", Icon: FileText },
  sheet: { label: "Spreadsheet", Icon: FileSpreadsheet },
  slides: { label: "Presentation", Icon: Presentation },
  pdf: { label: "PDF", Icon: FileType2 },
  image: { label: "Picture", Icon: ImageIcon },
  text: { label: "Text", Icon: FileText },
  other: { label: "File", Icon: FileText },
} as const;
export type Kind = keyof typeof KINDS;

/** What a file is, going by its name. */
export const kindOf = (name: string): Kind =>
  /\.doc[xm]$/i.test(name)
    ? "word"
    : /\.(?:xls[xm]|csv|tsv)$/i.test(name)
      ? "sheet"
      : /\.ppt[xm]$/i.test(name)
        ? "slides"
        : /\.pdf$/i.test(name)
          ? "pdf"
          : /\.(?:png|jpe?g|gif|webp|heic)$/i.test(name)
            ? "image"
            : "text";
