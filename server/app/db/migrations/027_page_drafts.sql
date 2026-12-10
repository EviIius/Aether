-- Filling forms on websites (P4.1). fill_page is a write tool: the model drafts values for
-- the page Aether's browser has open, and only the user's "Type into page" types them, after
-- checking the page is unchanged (its fingerprint). Nothing is ever submitted by Aether.
CREATE TABLE page_drafts (
  id TEXT PRIMARY KEY,
  chat_id TEXT REFERENCES chats(id) ON DELETE CASCADE,
  message_id TEXT REFERENCES messages(id) ON DELETE CASCADE,
  url TEXT NOT NULL,
  title TEXT NOT NULL DEFAULT '',
  fingerprint TEXT NOT NULL,
  values_json TEXT NOT NULL,
  sensitive_json TEXT NOT NULL DEFAULT '[]',
  typed_json TEXT NOT NULL DEFAULT '[]',
  status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending','typed','dismissed')),
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
CREATE INDEX page_drafts_message ON page_drafts(message_id);

-- What the user did through Aether's browser (typing approved values, pressing a button),
-- for the Activity log next to the agent's own tool calls. Field values are kept only for
-- fields that aren't sensitive; page text and pictures are never stored.
CREATE TABLE browser_activity (
  id TEXT PRIMARY KEY,
  created_at TEXT NOT NULL,
  tool TEXT NOT NULL,
  summary TEXT NOT NULL,
  status TEXT NOT NULL,
  detail TEXT,
  ms REAL
);
CREATE INDEX browser_activity_created ON browser_activity(created_at);
