-- Questions across recordings (SPEC §F24): what was said, in passages with times. Made from the
-- transcripts, which stay as they are; it goes with its recording and can be made again.
CREATE TABLE recording_index (
  attachment_id TEXT PRIMARY KEY REFERENCES attachments(id) ON DELETE CASCADE,
  stamp TEXT NOT NULL
);
CREATE TABLE recording_passages (
  id INTEGER PRIMARY KEY,
  attachment_id TEXT NOT NULL REFERENCES recording_index(attachment_id) ON DELETE CASCADE,
  ord INTEGER NOT NULL,
  first INTEGER NOT NULL,
  last INTEGER NOT NULL,
  starts REAL,
  ends REAL,
  text TEXT NOT NULL,
  UNIQUE(attachment_id, ord)
);
CREATE VIRTUAL TABLE recording_passages_fts USING fts5(
  text, content='recording_passages', content_rowid='id', tokenize='porter unicode61'
);
CREATE TRIGGER recording_passages_ai AFTER INSERT ON recording_passages BEGIN
  INSERT INTO recording_passages_fts(rowid,text) VALUES(new.id,new.text);
END;
CREATE TRIGGER recording_passages_ad AFTER DELETE ON recording_passages BEGIN
  INSERT INTO recording_passages_fts(recording_passages_fts,rowid,text)
  VALUES('delete',old.id,old.text);
END;
CREATE TABLE recording_vectors (
  passage_id INTEGER PRIMARY KEY REFERENCES recording_passages(id) ON DELETE CASCADE,
  model TEXT NOT NULL,
  embedding BLOB NOT NULL
);
-- A source of an answer can be a recording now, not only a file.
ALTER TABLE message_library_sources ADD COLUMN kind TEXT NOT NULL DEFAULT 'document';
ALTER TABLE message_library_sources ADD COLUMN dated TEXT;
-- The recordings a message was asked about, picked with @ or on the Meetings page.
ALTER TABLE messages ADD COLUMN recordings_json TEXT;
