import { lazy } from "react";
import {
  FileSpreadsheet,
  FileText,
  FileType2,
  Image as ImageIcon,
  Presentation,
} from "lucide-react";
import type { FileInfo } from "@/lib/api";
import type { FileModel, GridOp, SlideOp } from "@/lib/files";
import type { Marks } from "./marks";

const WordView = lazy(() => import("./WordView"));
const SheetView = lazy(() => import("./SheetView"));
const SlidesView = lazy(() => import("./SlidesView"));
const TextView = lazy(() => import("./TextView"));
export const ImageView = lazy(() => import("./ImageView"));
export const PdfView = lazy(() => import("./PdfView"));

/** What each editor hands the reader: how to save what's changed. */
export type Editor = {
  /** Saves the changes; the reader then reloads the file. */
  save: () => Promise<FileInfo | null>;
};

export type EditorProps<T = FileModel> = {
  ref_: string;
  info: FileInfo;
  model: T;
  /** Something changed that isn't saved yet. */
  onDirty: (dirty: boolean) => void;
  register: (editor: Editor | null) => void;
  /** Saves what's typed, then changes the file's structure: slides, or rows and columns that
   * come and go. */
  change: (change: { ops?: SlideOp[]; edits?: GridOp[] }) => Promise<boolean>;
  /** Drafted changes to look at: the file as they'd leave it, with nothing to type. */
  marks?: Marks;
};

export const ICONS = {
  word: FileText,
  sheet: FileSpreadsheet,
  slides: Presentation,
  pdf: FileType2,
  image: ImageIcon,
  text: FileText,
  other: FileText,
};

/** The view for a Word document, a workbook, a deck or a text file. */
export function ModelView({ model, ...props }: EditorProps) {
  return model.kind === "word" ? (
    <WordView {...props} model={model} />
  ) : model.kind === "sheet" ? (
    <SheetView {...props} model={model} />
  ) : model.kind === "slides" ? (
    <SlidesView {...props} model={model} />
  ) : (
    <TextView {...props} model={model} />
  );
}
