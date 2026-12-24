-- What a file in Files was before it was changed, to go back to: the reader saves what's typed
-- by itself. `saved_at` is when the file was last changed to be that; `kept_at` when it stopped
-- being it; `used_at` when a reader that opened it last built on it (files/earlier.py).
CREATE TABLE doc_versions (
  doc_id TEXT NOT NULL REFERENCES docs(id) ON DELETE CASCADE,
  version TEXT NOT NULL,
  path TEXT NOT NULL,
  bytes INTEGER NOT NULL,
  saved_at TEXT NOT NULL,
  kept_at TEXT NOT NULL,
  used_at TEXT NOT NULL,
  PRIMARY KEY (doc_id, version)
);
