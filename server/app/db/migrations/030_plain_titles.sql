-- Titles the model wrote with Markdown ("**Local AI Functionality Test**") read as plain
-- words. Only automatic titles; a title Jake typed stays exactly as he typed it.
UPDATE chats SET title = trim(replace(replace(replace(title, '**', ''), '__', ''), '`', ''))
WHERE title_source = 'auto' AND (title LIKE '%**%' OR title LIKE '%\_\_%' ESCAPE '\' OR title LIKE '%`%');
UPDATE chats SET title = trim(substr(title, 2)) WHERE title_source = 'auto' AND title LIKE '#%';
UPDATE chat_search SET title = (SELECT chats.title FROM chats WHERE chats.id = chat_search.chat_id)
WHERE chat_id IN (SELECT id FROM chats WHERE title_source = 'auto');
