-- A project is a folder that knows something (SPEC §F22): instructions that go along with each
-- of its chats, files of its own, and a face. Folders made before are projects without any.
ALTER TABLE folders ADD COLUMN instructions TEXT NOT NULL DEFAULT '';
ALTER TABLE folders ADD COLUMN icon TEXT;
ALTER TABLE folders ADD COLUMN color TEXT;
UPDATE folders SET icon='notes' WHERE name='Meeting notes';

-- A project's files are Library documents. One that was added to a project (shared=0) is only
-- for the projects it's in; one from the Library stays there for every chat.
ALTER TABLE library_documents ADD COLUMN shared INTEGER NOT NULL DEFAULT 1;
CREATE TABLE project_files (
  folder_id TEXT NOT NULL REFERENCES folders(id) ON DELETE CASCADE,
  document_id TEXT NOT NULL REFERENCES library_documents(id) ON DELETE CASCADE,
  created_at TEXT NOT NULL,
  PRIMARY KEY (folder_id, document_id)
);
CREATE INDEX project_files_document ON project_files(document_id);
