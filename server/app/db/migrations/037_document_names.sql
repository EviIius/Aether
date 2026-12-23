-- What an answer that's a document is called (SPEC §F12), set when it's finished: "Garden_Co-op_
-- Budget_2_Seed_Costs_Notes_2026-12-22", and whether it's notes. {"name": …, "notes": …}
ALTER TABLE messages ADD COLUMN document_json TEXT;
