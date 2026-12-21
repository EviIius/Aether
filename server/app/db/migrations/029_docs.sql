-- Aether's own files (Files): documents, workbooks, decks and others made or kept in Aether,
-- edited in place by the reader. The file itself is at `path` under the data folder.
CREATE TABLE docs (
  id TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  kind TEXT NOT NULL,
  path TEXT NOT NULL,
  bytes INTEGER NOT NULL,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
CREATE INDEX docs_updated ON docs(updated_at);
