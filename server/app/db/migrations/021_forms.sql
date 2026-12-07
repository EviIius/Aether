-- Forms: a fillable PDF the user attached keeps its original (attachments/<id>.pdf) so the
-- form filler can fill a copy. fill_form is a write tool: the model drafts values here, and
-- only the user's Save on the review card writes a filled copy. Nothing is ever submitted.
CREATE TABLE form_drafts (
  id TEXT PRIMARY KEY,
  attachment_id TEXT NOT NULL REFERENCES attachments(id) ON DELETE CASCADE,
  chat_id TEXT REFERENCES chats(id) ON DELETE CASCADE,
  message_id TEXT REFERENCES messages(id) ON DELETE CASCADE,
  values_json TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending','saved','dismissed')),
  filled INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
CREATE INDEX form_drafts_message ON form_drafts(message_id);
