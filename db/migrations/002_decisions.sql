-- Only for the previous nine-table design. Applying this to an empty DB is unnecessary.
-- An existing conflicting pair will abort the migration. Review those NDRs manually.
BEGIN;
LOCK TABLE actions IN SHARE ROW EXCLUSIVE MODE;
DO $migration$
DECLARE old_check text;
BEGIN
    SELECT conname INTO STRICT old_check FROM pg_constraint
    WHERE conrelid='actions'::regclass AND contype='c'
      AND pg_get_constraintdef(oid) LIKE '%replaces_action_id IS NULL%';
    EXECUTE format('ALTER TABLE actions DROP CONSTRAINT %I', old_check);
END;
$migration$;
ALTER TABLE actions ADD CONSTRAINT valid_replacement_kind CHECK
    (replaces_action_id IS NULL OR (kind IN ('reattempt','address') AND replaces_action_id <> id));
-- A decision to return and a decision to reattempt are mutually exclusive.
-- Each replacement references an existing successful root of the same kind.
CREATE UNIQUE INDEX one_delivery_decision ON actions (tenant_id, ndr_id)
    WHERE kind IN ('reattempt','rto') AND replaces_action_id IS NULL
      AND status IN ('proposed','pending','uncertain','succeeded');
CREATE OR REPLACE FUNCTION validate_replacement() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    previous actions%ROWTYPE;
    fields text[];
    field text;
    different boolean := false;
BEGIN
    IF NEW.replaces_action_id IS NULL THEN RETURN NEW; END IF;
    SELECT * INTO previous FROM actions WHERE id = NEW.replaces_action_id;
    IF NOT FOUND OR previous.status <> 'succeeded' OR previous.kind <> NEW.kind
       OR previous.tenant_id <> NEW.tenant_id OR previous.ndr_id <> NEW.ndr_id
       OR previous.awb <> NEW.awb OR previous.conversation_id IS DISTINCT FROM NEW.conversation_id
       OR NEW.status <> 'proposed' OR NEW.confirmed_at IS NOT NULL THEN
        RAISE EXCEPTION 'Use a fresh proposal for the same confirmed operation' USING ERRCODE = '23514';
    END IF;
    IF NEW.kind = 'address' THEN
        fields := ARRAY['line1','landmark','city','pincode'];
    ELSIF NEW.kind = 'reattempt' THEN
        fields := ARRAY['date','slot'];
    ELSE
        RAISE EXCEPTION 'This decision requires human review' USING ERRCODE = '23514';
    END IF;
    FOREACH field IN ARRAY fields LOOP
        IF coalesce(btrim(NEW.payload->>field),'') = '' THEN
            RAISE EXCEPTION 'Incomplete replacement' USING ERRCODE = '23514';
        END IF;
        IF lower(btrim(previous.payload->>field)) IS DISTINCT FROM lower(btrim(NEW.payload->>field)) THEN
            different := true;
        END IF;
    END LOOP;
    IF NOT different THEN
        RAISE EXCEPTION 'Replacement must change the slot or address' USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END;
$$;
COMMIT;
