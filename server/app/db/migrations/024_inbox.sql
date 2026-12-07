-- Waiting for you (P3): meeting notes that are ready, or couldn't be written, wait on the home
-- screen until they're opened or dismissed. Notes written before this were already seen.
ALTER TABLE meeting_notes ADD COLUMN seen_at TEXT;
UPDATE meeting_notes SET seen_at = updated_at WHERE status IN ('ready', 'failed');
