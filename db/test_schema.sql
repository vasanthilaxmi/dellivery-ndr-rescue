-- Run after schema.sql in a test database. Synthetic data only.
-- The rollback discards test rows. Identity sequences can still advance.
BEGIN;

DO $test$
DECLARE
    chat uuid;
    first_offer uuid;
    new_offer uuid;
    t text := gen_random_uuid()::text;
BEGIN
    INSERT INTO tenants (tenant_id, tms_key_ciphertext)
    VALUES (t, 'fixture-only'), (t || '-other', 'fixture-only');
    INSERT INTO ndr_events (tenant_id, ndr_id, awb, phone_hash, reason_code, attempted_at)
    VALUES (t, 'N1', 'AWB1', 'H1', 'CUSTOMER_NOT_REACHABLE', now()),
           (t, 'N2', 'AWB1', 'H1', 'ADDRESS_ISSUE', now()),
           (t || '-other', 'N1', 'AWB1', 'H1', 'ADDRESS_ISSUE', now());
    INSERT INTO ndr_events (tenant_id, ndr_id, awb, phone_hash, reason_code, attempted_at)
    VALUES (t, 'N1', 'AWB1', 'H1', 'CUSTOMER_NOT_REACHABLE', now())
    ON CONFLICT (tenant_id, ndr_id) DO NOTHING;
    IF FOUND THEN RAISE EXCEPTION 'Duplicate intake accepted'; END IF;
    INSERT INTO timeline_events (tenant_id, awb, ndr_id, event_type, actor)
    VALUES (t, 'AWB1', 'N1', 'CONTACT_QUEUED', 'system');
    IF (SELECT count(*) FROM shipment_timeline WHERE tenant_id = t AND awb = 'AWB1'
        AND conversation_id IS NULL) <> 3 THEN RAISE EXCEPTION 'Missing pre-chat history'; END IF;
    INSERT INTO conversations (tenant_id, ndr_id, awb)
    VALUES (t, 'N1', 'AWB1') RETURNING id INTO chat;
    INSERT INTO conversations (tenant_id, ndr_id, awb)
    VALUES (t, 'N1', 'AWB1') ON CONFLICT (tenant_id, ndr_id) DO NOTHING;
    IF FOUND THEN RAISE EXCEPTION 'Duplicate chat created'; END IF;
    INSERT INTO conversations (tenant_id, ndr_id, awb)
    VALUES (t, 'N2', 'AWB1'), (t || '-other', 'N1', 'AWB1');
    BEGIN
        INSERT INTO timeline_events (tenant_id, ndr_id, awb, conversation_id, event_type, actor)
        VALUES (t || '-other', 'N1', 'AWB1', chat, 'MISMATCH', 'system');
        RAISE EXCEPTION 'Cross-tenant link accepted';
    EXCEPTION WHEN foreign_key_violation THEN NULL;
    END;
    -- The customer replies just before a reminder would be sent.
    INSERT INTO messages (conversation_id, sender, body)
    VALUES (chat, 'ai', 'When can we deliver?');
    INSERT INTO reminders (conversation_id, due_at) VALUES (chat, now());
    IF NOT EXISTS (SELECT 1 FROM reminders_ready WHERE conversation_id = chat)
        THEN RAISE EXCEPTION 'Due reminder missing'; END IF;
    UPDATE conversations SET handled_by = 'human' WHERE id = chat AND version = 0;
    UPDATE conversations SET handled_by = 'bot' WHERE id = chat AND version = 0;
    IF FOUND THEN RAISE EXCEPTION 'Stale edit succeeded'; END IF;
    BEGIN
        INSERT INTO messages (conversation_id, sender, body) VALUES (chat, 'ai', 'Oops');
        RAISE EXCEPTION 'Bot interrupted takeover';
    EXCEPTION WHEN check_violation THEN NULL;
    END;
    IF EXISTS (SELECT 1 FROM reminders_ready WHERE conversation_id = chat)
        THEN RAISE EXCEPTION 'Automation active during takeover'; END IF;
    UPDATE conversations SET handled_by = 'bot' WHERE id = chat;
    INSERT INTO messages (conversation_id, sender, body)
    VALUES (chat, 'customer', 'Tomorrow morning');
    IF EXISTS (SELECT 1 FROM reminders_ready WHERE conversation_id = chat)
        THEN RAISE EXCEPTION 'Reminder still eligible after reply'; END IF;
    IF NOT EXISTS (SELECT 1 FROM conversations WHERE id = chat AND first_reply_at IS NOT NULL)
        THEN RAISE EXCEPTION 'Missing first reply time'; END IF;
    -- First proposal. The active-change index prevents a competing offer.
    UPDATE conversations SET state = 'awaiting_confirmation' WHERE id = chat;
    INSERT INTO actions (tenant_id, ndr_id, awb, conversation_id, kind, payload)
    VALUES (t, 'N1', 'AWB1', chat, 'reattempt', '{"date":"2026-12-23","slot":"morning","note":"First choice"}')
    RETURNING id INTO first_offer;
    BEGIN
        INSERT INTO actions (tenant_id, ndr_id, awb, conversation_id, kind, payload) VALUES (t, 'N1', 'AWB1', chat, 'prepaid', '{"mode":"prepaid"}');
        RAISE EXCEPTION 'Two active proposals allowed';
    EXCEPTION WHEN unique_violation THEN NULL;
    END;
    -- A correction replaces the old offer. A stale confirmation must affect zero rows.
    INSERT INTO messages (conversation_id, sender, body)
    VALUES (chat, 'customer', 'Actually, evening please');
    UPDATE actions SET status = 'cancelled', completed_at = now() WHERE id = first_offer;
    INSERT INTO actions (tenant_id, ndr_id, awb, conversation_id, kind, payload)
    VALUES (t, 'N1', 'AWB1', chat, 'reattempt', '{"date":"2026-12-23","slot":"evening","note":"Changed slot"}')
    RETURNING id INTO new_offer;
    IF NOT EXISTS (SELECT 1 FROM conversation_context WHERE id = chat
        AND proposal_id = new_offer AND pending_outcome->>'slot' = 'evening')
        THEN RAISE EXCEPTION 'Proposal out of sync'; END IF;
    BEGIN
        UPDATE actions SET payload = '{}' WHERE id = new_offer;
        RAISE EXCEPTION 'Mutable proposal';
    EXCEPTION WHEN check_violation THEN NULL;
    END;
    UPDATE actions SET status = 'pending', confirmed_at = now()
    WHERE id = first_offer AND conversation_id = chat AND status = 'proposed';
    IF FOUND THEN RAISE EXCEPTION 'Old proposal accepted'; END IF;
    -- Only the first successful transition may initiate the write.
    INSERT INTO messages (conversation_id, sender, body)
    VALUES (chat, 'ai', '23 December in the evening?'), (chat, 'customer', 'Yes');
    UPDATE actions SET status = 'pending', confirmed_at = now()
    WHERE id = new_offer AND conversation_id = chat AND status = 'proposed';
    IF NOT FOUND THEN RAISE EXCEPTION 'New proposal failed'; END IF;
    UPDATE actions SET status = 'pending', confirmed_at = now()
    WHERE id = new_offer AND conversation_id = chat AND status = 'proposed';
    IF FOUND THEN RAISE EXCEPTION 'Duplicate confirmation accepted'; END IF;
    UPDATE conversations SET state = 'processing' WHERE id = chat;
    UPDATE actions SET status = 'uncertain', last_error = 'TIMEOUT', retry_count = 1 WHERE id = new_offer;
    IF NOT EXISTS (SELECT 1 FROM actions WHERE id = new_offer AND idempotency_key = new_offer AND payload->>'slot' = 'evening')
        THEN RAISE EXCEPTION 'Lost action or changed payload'; END IF;
    -- Simulate TMS verification. Store the result and read the combined timeline.
    UPDATE actions SET status = 'succeeded', completed_at = now() WHERE id = new_offer;
    UPDATE conversations SET state = 'resolved', outcome = 'reattempt', resolved_at = now() WHERE id = chat;
    INSERT INTO timeline_events (tenant_id, awb, ndr_id, conversation_id, event_type, actor)
    VALUES (t, 'AWB1', 'N1', chat, 'REATTEMPT_VERIFIED', 'tms');
    IF (SELECT count(*) FROM shipment_timeline WHERE tenant_id = t AND awb = 'AWB1') <> 9
        THEN RAISE EXCEPTION 'Expected five messages, two intakes and two events'; END IF;
    BEGIN
        INSERT INTO actions (tenant_id, ndr_id, awb, conversation_id, kind, payload)
        VALUES (t,'N1','AWB1',chat,'reattempt','{"date":"2026-12-23","slot":"evening"}');
        RAISE EXCEPTION 'Duplicate after success';
    EXCEPTION WHEN unique_violation THEN NULL;
    END;
    BEGIN
        INSERT INTO actions (tenant_id, ndr_id, awb, conversation_id, kind, replaces_action_id, payload)
        VALUES (t,'N1','AWB1',chat,'reattempt',new_offer,'{"date":"2026-12-23","slot":"evening","note":"Different text"}');
        RAISE EXCEPTION 'Identical slot accepted as a replacement';
    EXCEPTION WHEN check_violation THEN NULL;
    END;
    INSERT INTO actions (tenant_id, ndr_id, awb, conversation_id, kind, replaces_action_id, payload)
    VALUES (t,'N1','AWB1',chat,'reattempt',new_offer,'{"date":"2026-12-24","slot":"morning"}');
    IF NOT EXISTS (SELECT 1 FROM actions WHERE replaces_action_id = new_offer AND status = 'proposed'
                   AND confirmed_at IS NULL) THEN RAISE EXCEPTION 'Replacement skipped confirmation'; END IF;
    UPDATE actions SET status = 'cancelled', completed_at = now() WHERE replaces_action_id = new_offer;
    -- PostgreSQL must reject a second reminder message even on a worker retry.
    SELECT id INTO chat FROM conversations WHERE tenant_id = t AND ndr_id = 'N2';
    INSERT INTO reminders (conversation_id, due_at) VALUES (chat, now());
    INSERT INTO messages (conversation_id, sender, body, is_reminder)
    VALUES (chat, 'ai', 'Can we help?', true);
    BEGIN
        INSERT INTO messages (conversation_id, sender, body, is_reminder)
        VALUES (chat, 'ai', 'Can we help?', true);
        RAISE EXCEPTION 'Duplicate reminder inserted';
    EXCEPTION WHEN check_violation OR unique_violation THEN NULL;
    END;
    -- An opt-out covers a second shipment, a future chat and both bot and human sends.
    INSERT INTO ndr_events (tenant_id, ndr_id, awb, phone_hash, reason_code, attempted_at)
    VALUES (t, 'N3', 'AWB2', 'H1', 'ADDRESS_ISSUE', now()),
           (t, 'N4', 'AWB3', 'H1', 'ADDRESS_ISSUE', now());
    INSERT INTO conversations (tenant_id, ndr_id, awb) VALUES (t, 'N3', 'AWB2');
    INSERT INTO reminders (conversation_id, due_at)
    SELECT id, now() FROM conversations WHERE tenant_id = t AND ndr_id = 'N3';
    INSERT INTO messages (conversation_id, sender, body) VALUES (chat, 'customer', ' stop ');
    IF (SELECT count(*) FROM actions WHERE tenant_id=t AND kind='opt_out') <> 3 OR
       NOT EXISTS (SELECT 1 FROM actions WHERE tenant_id=t AND kind='opt_out' AND awb='AWB3'
                   AND conversation_id IS NULL AND status='pending')
       THEN RAISE EXCEPTION 'Missing per-AWB STOP work'; END IF;
    IF NOT EXISTS (SELECT 1 FROM reminders r JOIN conversations c ON c.id = r.conversation_id
        WHERE c.tenant_id = t AND c.ndr_id = 'N3' AND r.cancelled_at IS NOT NULL)
        THEN RAISE EXCEPTION 'Second shipment reminder not cancelled'; END IF;
    BEGIN
        INSERT INTO messages (conversation_id, sender, body) VALUES (chat, 'ops', 'Follow-up');
        RAISE EXCEPTION 'Operator sent after STOP';
    EXCEPTION WHEN check_violation THEN NULL;
    END;
    INSERT INTO conversations (tenant_id, ndr_id, awb) VALUES (t, 'N4', 'AWB3') RETURNING id INTO chat;
    BEGIN
        INSERT INTO messages (conversation_id, sender, body) VALUES (chat, 'ai', 'Hello');
        RAISE EXCEPTION 'Future chat ignored STOP';
    EXCEPTION WHEN check_violation THEN NULL;
    END;
    INSERT INTO messages (conversation_id, sender, body)
    SELECT id, 'ai', 'Different tenant' FROM conversations WHERE tenant_id = t || '-other';
    IF NOT FOUND THEN RAISE EXCEPTION 'Missing other tenant'; END IF;
    RAISE NOTICE 'NDR schema checks passed';
END;
$test$;

ROLLBACK;
