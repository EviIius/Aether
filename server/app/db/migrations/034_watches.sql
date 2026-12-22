-- Watches (Jake, 22 December 2026): scheduled tasks that look at a page, or at the news on
-- something, and only speak up when what was asked about happens. `kind` stays 'chat' for
-- them (its CHECK can't be widened in place); a row with watch_json is a watch.
ALTER TABLE routines ADD COLUMN watch_json TEXT;  -- What to watch, and what it saw last.
ALTER TABLE messages ADD COLUMN watch_json TEXT;  -- On what a watch says in its chat.
