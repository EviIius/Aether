-- "Add my phone number too": a later draft of a form goes on from an earlier one. `base` is the
-- draft whose filled copy it adds to; `next` the draft an unsaved one's values moved on to.
ALTER TABLE form_drafts ADD COLUMN base TEXT;
ALTER TABLE form_drafts ADD COLUMN next TEXT;
