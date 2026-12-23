-- Changes a model drafted to a file, for Jake to apply (SPEC §F23). Nothing in a file changes
-- before that. `version` is the file they were drafted on, `applied_version` the one that
-- applying them left, and `had_copy` whether there was an edited copy before: for taking it back.
CREATE TABLE file_drafts (
  id TEXT PRIMARY KEY,
  ref TEXT NOT NULL,
  filename TEXT NOT NULL,
  kind TEXT NOT NULL,
  chat_id TEXT NOT NULL REFERENCES chats(id) ON DELETE CASCADE,
  message_id TEXT NOT NULL REFERENCES messages(id) ON DELETE CASCADE,
  version TEXT NOT NULL,
  changes_json TEXT NOT NULL,
  shown_json TEXT NOT NULL,
  effects_json TEXT NOT NULL DEFAULT '[]',
  status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending','applied','dismissed')),
  applied_version TEXT,
  had_copy INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
CREATE INDEX file_drafts_message ON file_drafts(message_id);
CREATE INDEX file_drafts_chat ON file_drafts(chat_id);

-- A file picked from Files, the Library or a project is that file, not a copy of it: `origin`
-- is its reader reference, where changes go.
ALTER TABLE attachments ADD COLUMN origin TEXT;
CREATE INDEX attachments_origin ON attachments(origin) WHERE origin IS NOT NULL;
