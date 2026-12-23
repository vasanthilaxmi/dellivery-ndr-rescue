-- A private, encrypted address draft for multi-turn corrections.
ALTER TABLE conversations ADD COLUMN IF NOT EXISTS address_draft bytea;
