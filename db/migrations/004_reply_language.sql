-- Existing messages stay unchanged. Only explicit preferences carry a value.
ALTER TABLE messages ADD COLUMN IF NOT EXISTS reply_language text CHECK (reply_language IN ('auto','en','hi','hinglish','ta'));
CREATE INDEX IF NOT EXISTS chat_language_choice ON messages (conversation_id, id DESC) WHERE reply_language IS NOT NULL;
