-- P1 agent loop: additive only. Older builds ignore the new column and table.
ALTER TABLE messages ADD COLUMN agent_json TEXT;  -- AgentInfo: steps, counters, limits

-- Activity log: every tool call the agent makes, kept with the message that made it.
-- Deleting the chat or message deletes its activity too.
CREATE TABLE tool_activity (
  id TEXT PRIMARY KEY,
  created_at TEXT NOT NULL,
  message_id TEXT NOT NULL REFERENCES messages(id) ON DELETE CASCADE,
  tool TEXT NOT NULL,
  tier TEXT NOT NULL CHECK (tier IN ('read','write','act')),
  summary TEXT NOT NULL,
  status TEXT NOT NULL CHECK (status IN ('done','failed','refused','skipped')),
  detail TEXT,
  ms REAL
);
CREATE INDEX tool_activity_created ON tool_activity(created_at DESC, id DESC);
CREATE INDEX tool_activity_message ON tool_activity(message_id);
