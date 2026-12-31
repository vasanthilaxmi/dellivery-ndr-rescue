-- Backward-compatible migration to add Telugu ('te') language support while preserving all existing data.
DO $$
DECLARE
    r RECORD;
BEGIN
    FOR r IN
        SELECT conname, conrelid::regclass AS tbl
        FROM pg_constraint
        WHERE contype = 'c'
          AND conrelid IN ('brand_config'::regclass, 'conversations'::regclass, 'messages'::regclass)
          AND pg_get_constraintdef(oid) LIKE '%hinglish%'
    LOOP
        EXECUTE format('ALTER TABLE %s DROP CONSTRAINT IF EXISTS %I', r.tbl, r.conname);
    END LOOP;
END $$;

ALTER TABLE brand_config
    DROP CONSTRAINT IF EXISTS brand_config_languages_check,
    ALTER COLUMN languages SET DEFAULT ARRAY['en','hi','hinglish','ta','te'],
    ADD CONSTRAINT brand_config_languages_check
        CHECK (cardinality(languages) > 0 AND languages <@ ARRAY['en','hi','hinglish','ta','te']);

ALTER TABLE conversations
    DROP CONSTRAINT IF EXISTS conversations_language_check,
    ADD CONSTRAINT conversations_language_check
        CHECK (language IN ('en', 'hi', 'hinglish', 'ta', 'te'));

ALTER TABLE messages
    DROP CONSTRAINT IF EXISTS messages_reply_language_check,
    ADD CONSTRAINT messages_reply_language_check
        CHECK (reply_language IN ('auto','en','hi','hinglish','ta','te'));