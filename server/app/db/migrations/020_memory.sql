-- Memory: short facts about the user that every chat and routine can use, all editable.
-- A fact the model suggests waits as 'pending' until the user saves it (a write tool needs
-- approval); only 'saved' facts reach a prompt.
CREATE TABLE memories (
  id TEXT PRIMARY KEY,
  text TEXT NOT NULL,
  source TEXT NOT NULL DEFAULT 'you' CHECK (source IN ('you','chat')),
  status TEXT NOT NULL DEFAULT 'saved' CHECK (status IN ('pending','saved')),
  chat_id TEXT REFERENCES chats(id) ON DELETE SET NULL,
  message_id TEXT REFERENCES messages(id) ON DELETE SET NULL,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
CREATE INDEX memories_updated ON memories(updated_at DESC);
