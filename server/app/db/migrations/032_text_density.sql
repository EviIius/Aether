-- What was learned about each model's tokens per character came mostly from short questions
-- with many tools, whose own words weren't counted: about twice the real number, so pages and
-- files were cut to half the size they could have, and long chats lost their start early.
-- It starts over from the default and learns only from calls that are mostly text.
UPDATE model_prefs SET tokens_per_char = NULL;
