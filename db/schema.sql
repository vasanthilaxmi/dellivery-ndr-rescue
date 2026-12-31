-- Dellivery NDR Rescue | PostgreSQL 14+
-- Apply once to an empty database. The TMS remains authoritative for shipments.
-- FastAPI must scope every lookup by tenant_id and check the caller's access.
-- Use an opaque tenant reference, never an API key. Do not log chat or payloads.

BEGIN;

-- Store only authenticated ciphertext produced by the application. The decryption
-- key belongs outside PostgreSQL. A reference must survive a worker restart.
CREATE TABLE tenants (
    tenant_id text PRIMARY KEY,
    tms_key_ciphertext bytea NOT NULL CHECK (octet_length(tms_key_ciphertext) > 0),
    created_at timestamptz NOT NULL DEFAULT now()
);

-- Optional overrides. A missing brand row uses application defaults.
-- STOP is mandatory, so it cannot be switched off by a brand.
CREATE TABLE brand_config (
    tenant_id text NOT NULL REFERENCES tenants(tenant_id),
    brand text NOT NULL CHECK (btrim(brand) <> ''),
    tone text NOT NULL DEFAULT 'polite',
    languages text[] NOT NULL DEFAULT ARRAY['en','hi','hinglish','ta','te'],
    allowed_actions text[] NOT NULL DEFAULT ARRAY['reattempt','address','prepaid','rto'],
    PRIMARY KEY (tenant_id, brand),
    CHECK (cardinality(languages) > 0 AND languages <@ ARRAY['en','hi','hinglish','ta','te']),
    CHECK (allowed_actions <@ ARRAY['reattempt','address','prepaid','rto'])
);

-- The first successful insert owns intake. Both poller and webhook use
-- ON CONFLICT (tenant_id, ndr_id) DO NOTHING RETURNING ndr_id.
-- phone_hash is a keyed fingerprint of the normalized phone, scoped to a tenant.
CREATE TABLE ndr_events (
    tenant_id text NOT NULL REFERENCES tenants(tenant_id),
    ndr_id text NOT NULL,
    awb text NOT NULL,
    brand text,
    phone_hash text NOT NULL CHECK (btrim(phone_hash) <> ''),
    reason_code text NOT NULL,
    attempted_at timestamptz NOT NULL,
    received_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    PRIMARY KEY (tenant_id, ndr_id),
    UNIQUE (tenant_id, ndr_id, awb)
);
CREATE INDEX customer_ndrs ON ndr_events (tenant_id, phone_hash);
CREATE INDEX shipment_ndrs ON ndr_events (tenant_id, awb, attempted_at);

CREATE TABLE opt_outs (
    tenant_id text NOT NULL REFERENCES tenants(tenant_id),
    phone_hash text NOT NULL CHECK (btrim(phone_hash) <> ''),
    stopped_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    PRIMARY KEY (tenant_id, phone_hash)
);

-- 1. One chat per failed attempt. The same AWB may have several NDRs.
CREATE TABLE conversations (
    id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id    text NOT NULL,
    ndr_id       text NOT NULL,
    awb          text NOT NULL,
    handled_by   text NOT NULL DEFAULT 'bot' CHECK (handled_by IN ('bot','human')),
    version      bigint NOT NULL DEFAULT 0 CHECK (version >= 0),
    address_draft bytea, -- encrypted incomplete address, excluded from the public chat view
    first_reply_at timestamptz,
    outcome      text,
    language     text CHECK (language IN ('en', 'hi', 'hinglish', 'ta', 'te')),
    state        text NOT NULL DEFAULT 'open'
                 CHECK (state IN ('open','awaiting_confirmation','processing',
                                  'resolved','closed','opted_out')),
    created_at   timestamptz NOT NULL DEFAULT now(),
    resolved_at  timestamptz,
    UNIQUE (tenant_id, ndr_id),
    UNIQUE (tenant_id, ndr_id, awb, id),
    FOREIGN KEY (tenant_id, ndr_id, awb) REFERENCES ndr_events(tenant_id, ndr_id, awb),
    CHECK ((state = 'resolved') = (resolved_at IS NOT NULL))
);
CREATE INDEX shipment_chats ON conversations (tenant_id, awb, created_at);
CREATE INDEX ops_queue ON conversations (tenant_id, state, created_at DESC);

-- One encrypted invitation per chat, independent of application restarts.
CREATE TABLE IF NOT EXISTS customer_invitations (
    conversation_id uuid PRIMARY KEY REFERENCES conversations(id) ON DELETE CASCADE,
    encrypted_ticket bytea NOT NULL
);

-- FastAPI supplies WHERE id = :id AND tenant_id = :tenant AND version = :seen.
-- If no row returns, reload the conversation before applying the customer's reply.
CREATE FUNCTION bump_version() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    NEW.version := OLD.version + 1;
    RETURN NEW;
END;
$$;
CREATE TRIGGER on_chat_update BEFORE UPDATE ON conversations
FOR EACH ROW EXECUTE FUNCTION bump_version();

-- 2. Each chat bubble is a row. An identity column breaks ties between timestamps.
-- Store display-safe text. Keep private address data out of model prompts and logs.
CREATE TABLE messages (
    id              bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    conversation_id uuid NOT NULL REFERENCES conversations(id),
    external_id     text CHECK (btrim(external_id) <> ''),
    UNIQUE (conversation_id, external_id),
    sender          text NOT NULL CHECK (sender IN ('customer','ai','ops')),
    body            text NOT NULL CHECK (btrim(body) <> ''),
    reply_language text CHECK (reply_language IN ('auto','en','hi','hinglish','ta','te')),
    is_reminder     boolean NOT NULL DEFAULT false,
    sent_at         timestamptz NOT NULL DEFAULT clock_timestamp(),
    CHECK (NOT is_reminder OR sender = 'ai')
);
CREATE INDEX chat_language_choice ON messages (conversation_id, id DESC) WHERE reply_language IS NOT NULL;
CREATE INDEX chat_history ON messages (conversation_id, id);
CREATE UNIQUE INDEX one_reminder_message ON messages (conversation_id) WHERE is_reminder;

-- Serialize STOP and web-chat sends across all shipments for the same contact.
-- Use READ COMMITTED. Always take the contact lock before row locks in FastAPI.
CREATE FUNCTION lock_contact(t text, h text) RETURNS void LANGUAGE sql AS $$
    SELECT pg_advisory_xact_lock(hashtextextended(t || ':' || h, 0));
$$;

CREATE FUNCTION suppress_contact() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    PERFORM lock_contact(NEW.tenant_id, NEW.phone_hash);
    UPDATE conversations c SET state = 'opted_out', outcome = 'opt_out'
    FROM ndr_events n
    WHERE c.tenant_id = n.tenant_id AND c.ndr_id = n.ndr_id
      AND n.tenant_id = NEW.tenant_id AND n.phone_hash = NEW.phone_hash
      AND c.state IN ('open','awaiting_confirmation','processing');
    UPDATE reminders r SET cancelled_at = clock_timestamp()
    FROM conversations c JOIN ndr_events n USING (tenant_id, ndr_id)
    WHERE r.conversation_id = c.id AND n.tenant_id = NEW.tenant_id
      AND n.phone_hash = NEW.phone_hash AND r.sent_at IS NULL AND r.cancelled_at IS NULL;
    RETURN NEW;
END;
$$;

-- 3. Save a proposal before asking for confirmation. If the customer changes
-- their mind, cancel that proposal and insert a new row in the same transaction.
-- The action UUID doubles as the TMS Idempotency-Key. Reuse it on retries.
CREATE TABLE actions (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id       text NOT NULL,
    ndr_id          text NOT NULL,
    awb             text NOT NULL,
    conversation_id uuid,
    replaces_action_id uuid REFERENCES actions(id),
    idempotency_key uuid GENERATED ALWAYS AS (id) STORED UNIQUE,
    last_error      text, -- sanitized error code only
    kind            text NOT NULL CHECK (kind IN ('reattempt','address','prepaid','rto','opt_out')),
    payload         jsonb NOT NULL CHECK (jsonb_typeof(payload) = 'object'),
    status          text NOT NULL DEFAULT 'proposed'
                    CHECK (status IN ('proposed','pending','uncertain','succeeded','failed','cancelled')),
    created_at      timestamptz NOT NULL DEFAULT now(),
    confirmed_at    timestamptz,
    completed_at    timestamptz,
    retry_count     integer NOT NULL DEFAULT 0 CHECK (retry_count >= 0),
    next_retry_at   timestamptz,
    FOREIGN KEY (tenant_id, ndr_id, awb) REFERENCES ndr_events(tenant_id, ndr_id, awb),
    FOREIGN KEY (tenant_id, ndr_id, awb, conversation_id)
        REFERENCES conversations(tenant_id, ndr_id, awb, id),
    CHECK (conversation_id IS NOT NULL OR kind = 'opt_out'),
    CONSTRAINT valid_replacement_kind CHECK (replaces_action_id IS NULL OR
        (kind IN ('reattempt','address') AND replaces_action_id <> id)),
    CHECK (kind = 'opt_out' OR status IN ('proposed','cancelled') OR confirmed_at IS NOT NULL),
    CHECK (kind <> 'opt_out' OR status <> 'proposed'),
    CHECK ((status IN ('succeeded','failed','cancelled')) = (completed_at IS NOT NULL))
);
-- An uncertain booking must be reconciled before another one can be proposed.
-- STOP bypasses normal confirmation and remains possible during reconciliation.
CREATE UNIQUE INDEX one_active_change ON actions (conversation_id)
    WHERE kind <> 'opt_out' AND status IN ('proposed','pending','uncertain');
-- A successful root continues to reserve its kind. A real slot change must
-- name the current booking. No two live replacements may branch from it.
CREATE UNIQUE INDEX one_root_per_kind ON actions (tenant_id, ndr_id, kind)
    WHERE replaces_action_id IS NULL AND status IN ('proposed','pending','uncertain','succeeded');
-- A decision to return and a decision to reattempt are mutually exclusive.
-- Each replacement references an existing successful root of the same kind.
CREATE UNIQUE INDEX one_delivery_decision ON actions (tenant_id, ndr_id)
    WHERE kind IN ('reattempt','rto') AND replaces_action_id IS NULL
      AND status IN ('proposed','pending','uncertain','succeeded');
CREATE UNIQUE INDEX one_replacement ON actions (replaces_action_id)
    WHERE replaces_action_id IS NOT NULL AND status IN ('proposed','pending','uncertain','succeeded');
CREATE UNIQUE INDEX one_opt_out ON actions (tenant_id, awb) WHERE kind = 'opt_out';
CREATE INDEX action_history ON actions (conversation_id, created_at);
CREATE INDEX retry_queue ON actions (next_retry_at) WHERE status IN ('pending','uncertain');

-- Protect the identity and payload of each attempt. A correction needs a new row.
CREATE FUNCTION keep_action_identity() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF OLD.status IN ('succeeded','cancelled','failed') AND NEW.status <> OLD.status THEN
        RAISE EXCEPTION 'Terminal action cannot reopen' USING ERRCODE = '23514';
    END IF;
    IF (NEW.id, NEW.tenant_id, NEW.ndr_id, NEW.awb, NEW.conversation_id, NEW.kind, NEW.payload, NEW.replaces_action_id)
       IS DISTINCT FROM (OLD.id, OLD.tenant_id, OLD.ndr_id, OLD.awb, OLD.conversation_id, OLD.kind, OLD.payload, OLD.replaces_action_id) THEN
        RAISE EXCEPTION 'Create a new proposal for a changed request' USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END;
$$;
CREATE TRIGGER immutable_request BEFORE UPDATE ON actions
FOR EACH ROW EXECUTE FUNCTION keep_action_identity();

-- A replacement is an explicit new proposal, never an implicit retry of "yes".
CREATE FUNCTION validate_replacement() RETURNS trigger LANGUAGE plpgsql AS $$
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
CREATE TRIGGER check_replacement BEFORE INSERT ON actions
FOR EACH ROW EXECUTE FUNCTION validate_replacement();

-- One authoritative proposal. Read pending_outcome here instead of copying JSON.
CREATE VIEW conversation_context AS
SELECT c.id,c.tenant_id,c.ndr_id,c.awb,c.handled_by,c.version,c.first_reply_at,c.outcome,
       c.language,c.state,c.created_at,c.resolved_at,n.brand,n.reason_code,n.attempted_at,a.id AS proposal_id,
       a.kind AS proposed_action, a.payload AS pending_outcome
FROM conversations c JOIN ndr_events n USING (tenant_id, ndr_id, awb)
LEFT JOIN actions a ON a.conversation_id = c.id AND a.status = 'proposed';

-- 4. One initial no-reply timer per conversation. Sending is a database insert
-- into the web chat. Mark it sent in the same transaction as that insert.
CREATE TABLE reminders (
    conversation_id uuid PRIMARY KEY REFERENCES conversations(id),
    due_at          timestamptz NOT NULL,
    sent_at         timestamptz,
    cancelled_at    timestamptz,
    handoff_due_at  timestamptz,
    CHECK (sent_at IS NULL OR cancelled_at IS NULL),
    CHECK (handoff_due_at IS NULL OR (sent_at IS NOT NULL AND handoff_due_at > sent_at))
);
CREATE INDEX due_reminders ON reminders (due_at)
    WHERE sent_at IS NULL AND cancelled_at IS NULL;

CREATE TRIGGER on_contact_opt_out BEFORE INSERT ON opt_outs
FOR EACH ROW EXECUTE FUNCTION suppress_contact();

-- Each tenant/AWB needs exactly one durable TMS opt-out, even without a chat.
-- New NDRs and STOP take the same contact lock, including during concurrent intake.
CREATE FUNCTION queue_opt_outs() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    PERFORM lock_contact(NEW.tenant_id, NEW.phone_hash);
    IF EXISTS (SELECT 1 FROM opt_outs WHERE tenant_id = NEW.tenant_id AND phone_hash = NEW.phone_hash) THEN
        INSERT INTO actions (tenant_id, ndr_id, awb, conversation_id, kind, payload, status, next_retry_at)
        SELECT DISTINCT ON (n.awb) n.tenant_id, n.ndr_id, n.awb, c.id, 'opt_out', '{}'::jsonb, 'pending', now()
        FROM ndr_events n LEFT JOIN conversations c USING (tenant_id, ndr_id, awb)
        WHERE n.tenant_id = NEW.tenant_id AND n.phone_hash = NEW.phone_hash
        ORDER BY n.awb, n.attempted_at DESC, n.ndr_id
        ON CONFLICT (tenant_id, awb) WHERE kind = 'opt_out' DO NOTHING;
    END IF;
    RETURN NEW;
END;
$$;
CREATE TRIGGER queue_on_stop AFTER INSERT ON opt_outs
FOR EACH ROW EXECUTE FUNCTION queue_opt_outs();
CREATE TRIGGER queue_on_intake AFTER INSERT ON ndr_events
FOR EACH ROW EXECUTE FUNCTION queue_opt_outs();

-- Lock BEFORE foreign-key checks. A competing insert must not hold a key-share
-- lock on the chat while it waits for the first writer to release this contact.
CREATE FUNCTION lock_message_contact() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    PERFORM lock_contact(n.tenant_id, n.phone_hash)
    FROM conversations c JOIN ndr_events n USING (tenant_id, ndr_id)
    WHERE c.id = NEW.conversation_id;
    RETURN NEW;
END;
$$;
CREATE TRIGGER serialize_chat BEFORE INSERT ON messages
FOR EACH ROW EXECUTE FUNCTION lock_message_contact();

-- Every AI or operator web-chat send goes through this check, even on retries.
-- A STOP message is recorded normally and suppresses contact in this transaction.
-- Run side effects only AFTER a successful insert. Replayed IDs do nothing.
CREATE FUNCTION guard_chat_message() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    contact ndr_events%ROWTYPE;
    chat conversations%ROWTYPE;
BEGIN
    SELECT n.* INTO STRICT contact FROM conversations c
    JOIN ndr_events n USING (tenant_id, ndr_id) WHERE c.id = NEW.conversation_id;
    SELECT * INTO STRICT chat FROM conversations WHERE id = NEW.conversation_id FOR NO KEY UPDATE;
    IF NEW.sender = 'customer' THEN
        UPDATE conversations SET first_reply_at = coalesce(first_reply_at, NEW.sent_at)
        WHERE id = chat.id;
        UPDATE reminders SET cancelled_at = clock_timestamp()
        WHERE conversation_id = chat.id AND sent_at IS NULL AND cancelled_at IS NULL;
        IF upper(btrim(NEW.body)) = 'STOP' THEN
            INSERT INTO opt_outs (tenant_id, phone_hash)
            VALUES (contact.tenant_id, contact.phone_hash) ON CONFLICT DO NOTHING;
        END IF;
    ELSE
        IF chat.state = 'opted_out' OR EXISTS (
            SELECT 1 FROM opt_outs o WHERE o.tenant_id = contact.tenant_id
            AND o.phone_hash = contact.phone_hash
        ) THEN
            RAISE EXCEPTION 'Customer opted out' USING ERRCODE = '23514';
        END IF;
        IF NEW.sender = 'ai' AND chat.handled_by = 'human' THEN
            RAISE EXCEPTION 'Human takeover active' USING ERRCODE = '23514';
        END IF;
        IF NEW.is_reminder THEN
            IF NOT EXISTS (SELECT 1 FROM reminders r WHERE r.conversation_id = chat.id
                AND r.due_at <= now() AND r.sent_at IS NULL AND r.cancelled_at IS NULL)
                OR chat.state <> 'open' OR chat.first_reply_at IS NOT NULL THEN
                RAISE EXCEPTION 'Reminder no longer due' USING ERRCODE = '23514';
            END IF;
            UPDATE reminders SET sent_at = NEW.sent_at WHERE conversation_id = chat.id;
        END IF;
    END IF;
    RETURN NEW;
END;
$$;

-- The scheduler must lock the conversation and recheck this view before sending.
-- Only the first outreach is eligible. A reply ends the no-reply workflow.
CREATE VIEW reminders_ready AS
SELECT c.tenant_id, r.conversation_id, r.due_at
FROM reminders r JOIN conversations c ON c.id = r.conversation_id
JOIN ndr_events n ON n.tenant_id = c.tenant_id AND n.ndr_id = c.ndr_id
WHERE c.state = 'open' AND c.handled_by = 'bot' AND r.due_at <= now()
  AND NOT EXISTS (SELECT 1 FROM opt_outs o WHERE o.tenant_id = c.tenant_id AND o.phone_hash = n.phone_hash)
  AND r.sent_at IS NULL AND r.cancelled_at IS NULL
  AND NOT EXISTS (
      SELECT 1 FROM messages m
      WHERE m.conversation_id = c.id AND (m.sender = 'customer' OR m.is_reminder)
  );

CREATE TRIGGER check_web_chat AFTER INSERT ON messages
FOR EACH ROW EXECUTE FUNCTION guard_chat_message();

-- 5. Operational events are distinct from chat bubbles. Examples include
-- HUMAN_TAKEOVER, TMS_TIMEOUT and REATTEMPT_VERIFIED.
-- Append events in the same transaction as the corresponding state change.
CREATE TABLE timeline_events (
    id              bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tenant_id       text NOT NULL,
    awb             text NOT NULL,
    ndr_id          text NOT NULL,
    conversation_id uuid,
    event_type      text NOT NULL,
    actor           text NOT NULL CHECK (actor IN ('system','customer','ai','ops','tms')),
    occurred_at     timestamptz NOT NULL DEFAULT clock_timestamp(),
    CHECK (event_type <> 'delivery_confirmed' OR actor = 'tms'),
    CHECK (event_type <> 'llm_usage' OR (
        details ?& ARRAY['model','input_tokens','output_tokens','cost_inr']
        AND jsonb_typeof(details->'input_tokens') = 'number'
        AND jsonb_typeof(details->'output_tokens') = 'number'
        AND jsonb_typeof(details->'cost_inr') = 'number'
        AND (details->>'cost_inr')::numeric >= 0
        AND (details->>'input_tokens')::numeric >= 0
        AND (details->>'output_tokens')::numeric >= 0)),
    details         jsonb NOT NULL DEFAULT '{}' CHECK (jsonb_typeof(details) = 'object'),
    FOREIGN KEY (tenant_id, ndr_id, awb) REFERENCES ndr_events(tenant_id, ndr_id, awb),
    FOREIGN KEY (tenant_id, ndr_id, awb, conversation_id)
        REFERENCES conversations(tenant_id, ndr_id, awb, id)
);
CREATE INDEX event_history ON timeline_events (tenant_id, awb, occurred_at, id);

-- Each successful recovery needs a later TMS-confirmed delivery on the same AWB.
-- Use the actual delivery timestamp from the TMS, never the poll time.
CREATE UNIQUE INDEX one_verified_delivery ON timeline_events (tenant_id, awb)
    WHERE actor = 'tms' AND event_type = 'delivery_confirmed';
CREATE VIEW rescued_shipments AS
SELECT e.tenant_id, e.awb, e.occurred_at AS delivered_at
FROM timeline_events e
WHERE e.actor = 'tms' AND e.event_type = 'delivery_confirmed'
  AND EXISTS (
      SELECT 1 FROM actions a
      WHERE a.tenant_id = e.tenant_id AND a.awb = e.awb
        AND a.status = 'succeeded' AND a.kind IN ('reattempt','address','prepaid')
        AND a.completed_at < e.occurred_at
  );

-- A received NDR appears even before a chat exists. No second intake event needed.
-- Filter by tenant_id and awb, then ORDER BY occurred_at, entry_type, entry_id.
CREATE VIEW shipment_timeline AS
SELECT n.tenant_id, n.awb, n.ndr_id, NULL::uuid AS conversation_id,
       n.received_at AS occurred_at, 'intake' AS entry_type, NULL::bigint AS entry_id,
       'tms' AS actor, 'NDR_RECEIVED' AS description,
       jsonb_build_object('reason_code', n.reason_code, 'attempted_at', n.attempted_at) AS details
FROM ndr_events n
UNION ALL
SELECT c.tenant_id, c.awb, c.ndr_id, c.id, m.sent_at, 'message', m.id, m.sender, m.body, '{}'::jsonb
FROM conversations c JOIN messages m ON m.conversation_id = c.id
UNION ALL
SELECT tenant_id, awb, ndr_id, conversation_id, occurred_at, 'event', id, actor, event_type, details
FROM timeline_events;

COMMIT;

-- Application rules for FastAPI
-- Lock the conversation row with SELECT ... FOR UPDATE before changing state.
-- Check STOP and human takeover first. Cancel outstanding reminders on reply.
-- Confirm only the displayed action ID with WHERE status = 'proposed'.
-- Commit the pending action before HTTP. Never hold a DB lock during a TMS call.
-- Only count a verified outcome as resolved. Keep the payload fixed across retries.
