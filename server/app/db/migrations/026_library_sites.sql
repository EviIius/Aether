-- Sites and feeds in the Library (P3.4): pages read from a site the user chose, or the items
-- of an RSS or Atom feed, kept in a collection and read again on a schedule.
CREATE TABLE library_sites (
  id TEXT PRIMARY KEY,
  kind TEXT NOT NULL CHECK (kind IN ('site','feed')),
  url TEXT NOT NULL,
  title TEXT NOT NULL DEFAULT '',
  collection_id TEXT REFERENCES library_collections(id) ON DELETE SET NULL,
  max_pages INTEGER NOT NULL DEFAULT 50,
  refresh_days INTEGER,               -- NULL: only read again when asked
  status TEXT NOT NULL DEFAULT 'queued'
    CHECK (status IN ('queued','reading','ready','failed')),
  detail TEXT,
  pages INTEGER NOT NULL DEFAULT 0,
  last_read_at TEXT,
  next_read_at TEXT,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  UNIQUE (kind, url)
);
CREATE TABLE library_site_pages (
  site_id TEXT NOT NULL REFERENCES library_sites(id) ON DELETE CASCADE,
  url TEXT NOT NULL,
  sha256 TEXT NOT NULL,                -- of the Markdown saved, to skip unchanged pages
  document_id TEXT REFERENCES library_documents(id) ON DELETE SET NULL,
  read_at TEXT NOT NULL,
  PRIMARY KEY (site_id, url)
);
