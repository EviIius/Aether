-- Everything on a schedule on one page, and the daily brief (Jake, 22 December 2026).
-- kind: 'chat' asks the task's prompt in its chat; 'brief' is the daily brief, one at most.
ALTER TABLE routines ADD COLUMN kind TEXT NOT NULL DEFAULT 'chat' CHECK (kind IN ('chat','brief'));
ALTER TABLE routines ADD COLUMN brief_json TEXT;  -- {"place": "Denver", "topics": ["..."]}
CREATE UNIQUE INDEX routines_one_brief ON routines(kind) WHERE kind = 'brief';
-- 1 while a scheduled run that failed waits for its one more try.
ALTER TABLE routines ADD COLUMN retrying INTEGER NOT NULL DEFAULT 0;
ALTER TABLE routine_runs ADD COLUMN finished_at TEXT;
-- What the host gathered for a brief: its day, weather and topics, and when it was read.
ALTER TABLE messages ADD COLUMN brief_json TEXT;
