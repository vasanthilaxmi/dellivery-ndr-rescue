"""Small PostgreSQL + HTTPX integration for booking, STOP and delivery verification.

Use an autocommit psycopg connection per handler. Pass a tenant-specific HTTPX
client with authentication, timeouts and rate limiting. No API keys go into SQL.
The caller supplies validated slots and binds a confirmation to the displayed
proposal ID. Never interpret a bare "yes" as a request to create a proposal.
"""

from datetime import datetime, timezone
from urllib.parse import quote

import httpx
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from . import conversation as conv
from . import dialogue, slots


def append_customer(db, tenant, chat, text, external_id=None):
    """Returns None for a replay. End the turn immediately in that case."""
    return db.execute(
        """
        INSERT INTO messages (conversation_id, sender, body, external_id)
        SELECT id, 'customer', %s, %s FROM conversations
        WHERE tenant_id=%s AND id=%s
        ON CONFLICT (conversation_id,external_id) DO NOTHING RETURNING id
    """,
        (text, external_id, tenant, chat),
    ).fetchone()


def accept_proposal(db, tenant, chat, proposal, external_id=None, *, body="Yes"):
    """Only one Yes can move this proposal to pending. Commit before HTTP."""
    with db.transaction():
        if not append_customer(db, tenant, chat, body, external_id):
            return None
        # The message trigger already holds the contact and chat locks.
        accepted = db.execute(
            """
            UPDATE actions a SET status='pending', confirmed_at=clock_timestamp()
            FROM conversations c JOIN ndr_events n USING (tenant_id,ndr_id,awb)
            WHERE a.conversation_id=c.id AND c.id=%s AND c.tenant_id=%s
              AND NOT EXISTS (SELECT 1 FROM brand_config b WHERE b.tenant_id=n.tenant_id
                              AND b.brand=n.brand AND NOT ('reattempt'=ANY(b.allowed_actions)))
              AND a.id=%s AND a.status='proposed' AND a.kind='reattempt'
              AND c.state='awaiting_confirmation' AND c.handled_by='bot'
              AND NOT EXISTS (SELECT 1 FROM opt_outs o WHERE o.tenant_id=c.tenant_id
                              AND o.phone_hash=n.phone_hash)
            RETURNING a.id
        """,
            (chat, tenant, proposal),
        ).fetchone()
        if not accepted:
            return None
        db.execute("UPDATE conversations SET state='processing' WHERE id=%s", (chat,))
        return accepted[0]


def matches(action, shipment):
    if shipment.get("awb") != action["awb"]:
        return False
    if action["kind"] == "opt_out":
        return shipment.get("opted_out") is True
    if action["kind"] == "address":
        addr = shipment.get("address") or {}
        return all(
            str(addr.get(k, "")).strip().casefold()
            == str(action["payload"][k]).strip().casefold()
            for k in ("line1", "landmark", "city", "pincode")
        )
    if action["kind"] == "rto":
        return shipment.get("status") == "RTO_CONFIRMED"
    if action["kind"] == "prepaid":
        return shipment.get("payment_mode") in ("PREPAID", "PREPAID_PENDING")
    slot = shipment.get("next_attempt") or {}
    return shipment.get("status") == "REATTEMPT_SCHEDULED" and all(
        slot.get(k) == action["payload"][k] for k in ("date", "slot")
    )


def reject_write(db, action, status, notify, *, policy_block=False):
    """Stop retrying a rejected request. Persist only a safe error code."""
    # jobs uses dispatch in its worker. Import the handoff helpers at call time.
    from .jobs import handoff, locked_chat

    chat = action["conversation_id"]
    with db.transaction():
        case = locked_chat(db, chat) if chat else None
        changed = db.execute(
            """UPDATE actions SET status='failed', completed_at=clock_timestamp(),
               next_retry_at=NULL, last_error=%s
               WHERE id=%s AND status IN ('pending','uncertain') RETURNING id""",
            ("STATE_CHANGED" if policy_block else f"HTTP_{status}", action["id"]),
        ).fetchone()
        if not changed:
            return "skipped"
        db.execute(
            """INSERT INTO timeline_events
               (tenant_id,ndr_id,awb,conversation_id,event_type,actor,details)
               VALUES (%s,%s,%s,%s,%s,%s,%s)""",
            (
                action["tenant_id"],
                action["ndr_id"],
                action["awb"],
                chat,
                "shipment_review" if policy_block else "tms_write_rejected",
                "system" if policy_block else "tms",
                Jsonb({"action_id": str(action["id"]), "http_status": status}),
            ),
        )
        # Never send an opt-out receipt or interrupt a staff conversation.
        if case and action["kind"] != "opt_out" and case["state"] == "processing":
            replies = handoff(db, case, "write_rejected_review", notice=notify)
            if replies:
                return replies[0]["text"]
    return "skipped"


def dispatch(db, client, tenant, action_id, *, notify=False):
    """Try one queued action. Unverified results stay uncertain for reconciliation."""
    with db.cursor(row_factory=dict_row) as cur:
        a = cur.execute(
            """
            SELECT a.* FROM actions a JOIN ndr_events n USING (tenant_id,ndr_id,awb)
            LEFT JOIN conversations c ON c.id=a.conversation_id
            WHERE a.tenant_id=%s AND a.id=%s AND a.status IN ('pending','uncertain')
              AND (a.kind='opt_out' OR (a.kind IN ('reattempt','address','prepaid','rto') AND c.state='processing'
               AND c.handled_by='bot' AND NOT EXISTS (
                SELECT 1 FROM opt_outs o WHERE o.tenant_id=n.tenant_id AND o.phone_hash=n.phone_hash)))
        """,
            (tenant, action_id),
        ).fetchone()
    if not a:
        return "skipped"
    path = "/v1/shipments/" + quote(a["awb"], safe="")
    kind = a["kind"]
    endpoint = {"opt_out": "opt-out", "prepaid": "payment-mode"}.get(kind, kind)
    shipment = {}

    def verify():
        nonlocal shipment
        try:
            shipment = client.get(path).raise_for_status().json()
            return matches(a, shipment)
        except (httpx.HTTPError, ValueError, AttributeError):
            return False

    def uncertain():
        db.execute(
            """INSERT INTO timeline_events
            (tenant_id,ndr_id,awb,conversation_id,event_type,actor,details)
            VALUES (%s,%s,%s,%s,'write_unverified','system',%s)""",
            (
                tenant,
                a["ndr_id"],
                a["awb"],
                a["conversation_id"],
                Jsonb({"action_id": str(action_id)}),
            ),
        )
        db.execute(
            """UPDATE actions SET status='uncertain', last_error='UNVERIFIED',
                      next_retry_at=clock_timestamp() + make_interval(secs=>least(900,15 * power(2,least(retry_count,6))::int))
                      WHERE id=%s AND status IN ('pending','uncertain')""",
            (a["id"],),
        )

    verified = False
    if a["status"] == "uncertain":
        verified = verify()
        if not verified:
            db.execute(
                """UPDATE actions SET retry_count=retry_count+1
                          WHERE id=%s AND status='uncertain'""",
                (a["id"],),
            )
    # Check again before a confirmed write, including worker retries.
    # A timeout is never evidence that an order is open.
    if notify and kind != "opt_out" and not verified:
        if a["status"] == "pending":
            shipment = conv.shipment(client, a["awb"])
        if not isinstance(shipment, dict) or shipment.get("awb") != a["awb"] or not shipment.get("status"):
            uncertain()
            return "uncertain"
        if conv.closed(shipment):
            return conv.stop_closed_write(db, a, notify)
        if ((kind == "prepaid" and shipment.get("payment_mode") != "COD")
                or (kind == "rto" and shipment.get("status") == "REATTEMPT_SCHEDULED")
                or (kind in ("prepaid", "address") and shipment.get("status") not in ("NDR", "REATTEMPT_SCHEDULED"))):
            return reject_write(db, a, None, notify, policy_block=True)
        if not db.execute(
            """SELECT 1 FROM conversations c JOIN ndr_events n USING(tenant_id,ndr_id,awb)
               WHERE c.id=%s AND c.state='processing' AND c.handled_by='bot'
               AND NOT EXISTS (SELECT 1 FROM opt_outs o WHERE o.tenant_id=n.tenant_id
                               AND o.phone_hash=n.phone_hash)""",
            (a["conversation_id"],),
        ).fetchone():
            return "skipped"
    if not verified and kind == "reattempt" and notify:
        from datetime import date

        if not slots.allowed(date.fromisoformat(a["payload"]["date"]), slots.today()):
            if not verify():
                uncertain()
                return "uncertain"
            verified = True
    if not verified:
        try:
            result = client.post(
                path + "/" + endpoint,
                json=a["payload"],
                headers={"Idempotency-Key": str(a["idempotency_key"])},
            )
            if result.status_code in (400, 401):
                return reject_write(db, a, result.status_code, notify)
            shipment = result.raise_for_status().json()
            verified = matches(a, shipment)
        except (httpx.HTTPError, ValueError, AttributeError):
            verified = False
        if not verified:
            uncertain()
            if not verify():
                return "uncertain"

    with db.transaction():
        # Take the contact lock before locking any conversation, as STOP does.
        db.execute(
            "SELECT lock_contact(tenant_id,phone_hash) FROM ndr_events WHERE tenant_id=%s AND ndr_id=%s",
            (tenant, a["ndr_id"]),
        )
        changed = db.execute(
            """UPDATE actions SET status='succeeded', completed_at=clock_timestamp(),next_retry_at=NULL,last_error=NULL
           WHERE id=%s AND status IN ('pending','uncertain') RETURNING id""",
            (a["id"],),
        ).fetchone()
        if not changed:
            return "skipped"
        db.execute(
            """INSERT INTO timeline_events(tenant_id,ndr_id,awb,conversation_id,event_type,actor,details)
            VALUES (%s,%s,%s,%s,%s,'tms',%s)""",
            (
                tenant,
                a["ndr_id"],
                a["awb"],
                a["conversation_id"],
                kind + "_verified",
                Jsonb({"action_id": str(action_id)}),
            ),
        )
        if kind != "opt_out":
            row = db.execute(
                """UPDATE conversations SET state='resolved', outcome=%s,resolved_at=clock_timestamp()
             WHERE id=%s AND state='processing' RETURNING language,handled_by""",
                (kind, a["conversation_id"]),
            ).fetchone()
            if notify and row and row[1] == "bot":
                body = dialogue.completed(row[0], kind, a["payload"], shipment)
                if kind == "reattempt":
                    body = dialogue.schedule_text(db, a["conversation_id"], row[0], a["payload"], body, completed=True)
                if kind == "address":
                    followup = conv.after_address(db, a, row[0])
                    if followup:
                        body += " " + followup
                db.execute(
                    "INSERT INTO messages(conversation_id,sender,body) VALUES (%s,'ai',%s)",
                    (a["conversation_id"], body),
                )
                return body
    return "succeeded"


def poll_delivery(db, client, tenant, awb):
    """One poll for an eligible shipment. Map an explicit, timestamped TMS event.

    DELIVERED is a proposed sandbox mapping. Verify the spelling on a delivered
    shipment before enabling it in production. Never infer delivery from a booking.
    """
    shipment = client.get("/v1/shipments/" + quote(awb, safe="")).raise_for_status().json()
    if (not isinstance(shipment, dict) or shipment.get("awb") != awb
            or shipment.get("status") != "DELIVERED" or not isinstance(shipment.get("timeline"), list)):
        return False
    for entry in shipment["timeline"]:
        if not isinstance(entry, dict) or entry.get("event") != "DELIVERED":
            continue
        try:
            when = datetime.fromisoformat(entry["at"].replace("Z", "+00:00"))
        except (ValueError, KeyError, AttributeError):
            continue
        if when.tzinfo is None or when > datetime.now(timezone.utc):
            continue
        row = db.execute(
            """
            INSERT INTO timeline_events (tenant_id,awb,ndr_id,conversation_id,event_type,actor,occurred_at)
            SELECT tenant_id,awb,ndr_id,conversation_id,'delivery_confirmed','tms',%s
            FROM actions WHERE tenant_id=%s AND awb=%s AND status='succeeded'
              AND kind IN ('reattempt','address','prepaid') AND completed_at < %s
            ORDER BY completed_at DESC, id LIMIT 1
            ON CONFLICT DO NOTHING RETURNING id
        """,
            (when, tenant, awb, when),
        ).fetchone()
        if row:
            return True
    return False
