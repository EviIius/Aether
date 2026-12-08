-- A routine can file each result into the Library: unfiled, or into one collection.
-- Deleting the collection keeps the routine filing, unfiled.
ALTER TABLE routines ADD COLUMN library INTEGER NOT NULL DEFAULT 0;
ALTER TABLE routines ADD COLUMN collection_id TEXT REFERENCES library_collections(id) ON DELETE SET NULL;
