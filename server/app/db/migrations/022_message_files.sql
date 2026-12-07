-- Answers that come with a Word or Excel file: the kinds the user's message asked for
-- (["docx"], ["xlsx"] or both). The file itself is made from the answer when downloaded.
ALTER TABLE messages ADD COLUMN files_json TEXT;
