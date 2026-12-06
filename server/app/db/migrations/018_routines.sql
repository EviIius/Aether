-- Routines: a chat thread with a schedule. Each run adds a turn to the thread.
CREATE TABLE routines (
  id TEXT PRIMARY KEY,
  chat_id TEXT NOT NULL UNIQUE REFERENCES chats(id) ON DELETE CASCADE,
  prompt TEXT NOT NULL,
  schedule_json TEXT NOT NULL,  -- {"days":[0..6 Mon-Sun],"time":"HH:MM","tz":"Area/City"}
  enabled INTEGER NOT NULL DEFAULT 1,
  next_run_at TEXT,             -- UTC; NULL while paused
  last_run_at TEXT,
  last_status TEXT,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
CREATE TABLE routine_runs (
  id TEXT PRIMARY KEY,
  routine_id TEXT NOT NULL REFERENCES routines(id) ON DELETE CASCADE,
  scheduled_for TEXT,           -- NULL for "Run now"
  started_at TEXT NOT NULL,
  status TEXT NOT NULL CHECK (status IN ('running','complete','error','stopped','skipped')),
  user_message_id TEXT,
  assistant_message_id TEXT,
  detail TEXT
);
CREATE INDEX routine_runs_routine ON routine_runs(routine_id, started_at DESC);
