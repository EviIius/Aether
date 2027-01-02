-- Steps on a picture or a PDF (SPEC §F28). `result_json` is what they come to: its name, how large
-- it is, which pages are different. `made_ref` is the file in Files where that was kept as a new
-- one, and `next_id` the draft of a later answer that goes on from this one.
ALTER TABLE file_drafts ADD COLUMN result_json TEXT;
ALTER TABLE file_drafts ADD COLUMN made_ref TEXT;
ALTER TABLE file_drafts ADD COLUMN next_id TEXT;
