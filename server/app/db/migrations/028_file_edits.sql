-- Aether's file reader: Jake's edited copy of a file he opened (a chat attachment, a Library
-- document, a Word or Excel file made from an answer, a filled form). The original is never
-- changed; the edited copy is what Download gives until he goes back to the original.
CREATE TABLE file_edits (
  ref TEXT PRIMARY KEY,               -- attachment:<id>, library:<id>, answer:<id>:docx, form:<id>
  filename TEXT NOT NULL,
  mime_type TEXT NOT NULL,
  path TEXT NOT NULL,                 -- relative to DATA_DIR
  bytes INTEGER NOT NULL,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
