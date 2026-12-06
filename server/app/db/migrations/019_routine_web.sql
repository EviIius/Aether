-- Routines search the web unless told not to: most of them ask about something current.
ALTER TABLE routines ADD COLUMN web INTEGER NOT NULL DEFAULT 1;
