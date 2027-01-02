import { createContext } from "react";
import { files } from "@/lib/files";

/** Where a small picture of a file comes from. Only /design has others. */
export const LookOf = createContext(files.look);

/** Pixels across: enough for a card on a sharp screen, and for a page in a row of them. */
export const WIDE = 1280;
export const PAGE = 420;
