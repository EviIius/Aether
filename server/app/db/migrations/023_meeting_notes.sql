-- Meeting notes (P3): which recordings have had notes written, and where. A recording whose
-- transcript was ready before notes were turned on is recorded as skipped.
CREATE TABLE meeting_notes (
  attachment_id TEXT PRIMARY KEY REFERENCES attachments(id) ON DELETE CASCADE,
  chat_id TEXT REFERENCES chats(id) ON DELETE SET NULL,
  message_id TEXT REFERENCES messages(id) ON DELETE SET NULL,
  status TEXT NOT NULL CHECK (status IN ('skipped','running','ready','failed')),
  detail TEXT,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
CREATE INDEX meeting_notes_created ON meeting_notes(created_at);
-- A user message can carry a recording's transcript by reference (the notes request). No
-- foreign key: if the recording is deleted, the chat still counts as a recording chat.
ALTER TABLE messages ADD COLUMN transcript_of TEXT;
