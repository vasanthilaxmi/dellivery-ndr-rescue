"""Durable work is selected from PostgreSQL. One scheduler per server process."""

import logging
import os
from contextlib import asynccontextmanager, contextmanager
from threading import Event, Thread

import httpx
from cryptography.fernet import Fernet
from psycopg.rows import dict_row

from . import dialogue
from .recovery import dispatch, poll_delivery

log = logging.getLogger(__name__)


def audit(db, c, name, actor="system"):
    db.execute(
        """INSERT INTO timeline_events(tenant_id,ndr_id,awb,conversation_id,event_type,actor)
        VALUES (%s,%s,%s,%s,%s,%s)""",
        (c["tenant_id"], c["ndr_id"], c["awb"], c["id"], name, actor),
    )


def handoff(db, c, reason="operator_review", notice=True, actor="system"):
    chat = c["id"]
    if c["handled_by"] == "human":
        return []
    replies = []
    if notice:
        msg = dialogue.line(c["language"], "retry" if reason == "retry_escalated" else "review")
        db.execute(
            "INSERT INTO messages(conversation_id,sender,body) VALUES (%s,'ai',%s)",
            (chat, msg),
        )
        replies = [{"text": msg}]
    db.execute(
        "UPDATE reminders SET cancelled_at=now() WHERE conversation_id=%s AND sent_at IS NULL AND cancelled_at IS NULL",
        (chat,),
    )
    db.execute(
        "UPDATE actions SET status='cancelled',completed_at=now() WHERE conversation_id=%s AND status='proposed'",
        (chat,),
    )
    db.execute(
        """UPDATE conversations SET handled_by='human',state=CASE WHEN state IN ('awaiting_confirmation','processing') THEN 'open' ELSE state END WHERE id=%s""",
        (chat,),
    )
    audit(db, c, reason, actor)
    return replies


def locked_chat(db, chat):
    db.execute(
        """SELECT lock_contact(n.tenant_id,n.phone_hash) FROM conversations c
          JOIN ndr_events n USING (tenant_id,ndr_id) WHERE c.id=%s""",
        (chat,),
    )
    with db.cursor(row_factory=dict_row) as cur:
        return cur.execute(
            "SELECT * FROM conversations WHERE id=%s FOR UPDATE", (chat,)
        ).fetchone()


@contextmanager
def incoming_reply(db, chat):
    # Shared session marker, separate from the contact/row locks. The timer
    # never waits on it. No database transaction is held open during HTTP.
    db.execute("SELECT pg_advisory_lock_shared(7319, hashtext(%s::text))", (chat,))
    try:
        yield
    finally:
        db.execute("SELECT pg_advisory_unlock_shared(7319, hashtext(%s::text))", (chat,))


def timers(db):
    due = db.execute("""SELECT conversation_id FROM reminders_ready UNION
         SELECT r.conversation_id FROM reminders r JOIN conversations c ON c.id=r.conversation_id
         WHERE r.handoff_due_at<=now() AND c.handled_by='bot' AND c.state='open' AND c.first_reply_at IS NULL LIMIT 100""").fetchall()
    for (chat,) in due:
        with db.transaction():
            c = locked_chat(db, chat)
            if c["first_reply_at"] or c["handled_by"] != "bot" or c["state"] != "open":
                continue
            # A reply may already be queued behind the worker's contact lock.
            if not db.execute(
                "SELECT pg_try_advisory_xact_lock(7319, hashtext(%s::text))", (chat,)
            ).fetchone()[0]:
                continue
            if db.execute(
                "SELECT 1 FROM reminders_ready WHERE conversation_id=%s", (chat,)
            ).fetchone():
                db.execute(
                    "INSERT INTO messages(conversation_id,sender,body,is_reminder) VALUES (%s,'ai',%s,true)",
                    (chat, dialogue.line(c["language"], "reminder")),
                )
                db.execute(
                    "UPDATE reminders SET handoff_due_at=sent_at+make_interval(secs=>%s) WHERE conversation_id=%s",
                    (max(1, int(os.getenv("HANDOFF_SECONDS", "3600"))), chat),
                )
                audit(db, c, "reminder_sent")
            elif db.execute(
                "SELECT 1 FROM reminders WHERE conversation_id=%s AND handoff_due_at<=now()",
                (chat,),
            ).fetchone():
                handoff(db, c, "no_response", False)


def reconcile(db, client, secret):
    # Short leases allow a restarted process to reclaim interrupted writes.
    for _ in range(12):
        job = db.execute("""WITH pick AS (
            SELECT a.id FROM actions a LEFT JOIN conversations c ON c.id=a.conversation_id
            WHERE a.status IN ('pending','uncertain')
            AND coalesce(a.next_retry_at,a.created_at+interval '2 minutes')<=now()
            AND (a.kind='opt_out' OR (c.handled_by='bot' AND c.state='processing'))
            ORDER BY a.next_retry_at LIMIT 1 FOR UPDATE OF a SKIP LOCKED)
            UPDATE actions a SET next_retry_at=now()+interval '3 minutes'
            FROM pick, tenants t WHERE a.id=pick.id AND t.tenant_id=a.tenant_id
            RETURNING a.id,a.tenant_id,t.tms_key_ciphertext,a.conversation_id,a.retry_count,a.kind""").fetchone()
        if not job:
            break
        action, tenant, key, chat, count, kind = job
        with client(Fernet(secret).decrypt(bytes(key)).decode(), tenant) as api:
            outcome = dispatch(db, api, tenant, action, notify=True)
        if outcome == "uncertain" and count >= 4 and kind != "opt_out":
            with db.transaction():
                c = locked_chat(db, chat)
                if c["state"] == "processing":
                    handoff(db, c, "retry_escalated")


def check_delivery(db, client, secret):
    rows = db.execute("""SELECT DISTINCT a.tenant_id,a.awb,t.tms_key_ciphertext FROM actions a
        JOIN tenants t USING(tenant_id) LEFT JOIN rescued_shipments r USING(tenant_id,awb)
        WHERE a.status='succeeded' AND a.kind IN ('address','prepaid','reattempt')
        AND r.awb IS NULL AND a.tenant_id NOT LIKE 'demo-%%'
        ORDER BY 1,2""").fetchall()
    for tenant, awb, key in rows:
        with client(Fernet(secret).decrypt(bytes(key)).decode(), tenant) as api:
            try:
                poll_delivery(db, api, tenant, awb)
            except (httpx.HTTPError, ValueError):
                continue


def scheduler(database, client, secret, poll, enabled):
    @asynccontextmanager
    async def lifespan(app):
        stop = Event()

        def loop(task, period):
            delay = 0 if task is poll else period
            while not stop.wait(delay):
                delay = period
                try:
                    with database() as db:
                        task(db)
                except Exception as exc:
                    log.warning("Background task deferred (%s)", type(exc).__name__)

        if enabled:
            tasks = [
                (timers, 10),
                (lambda db: reconcile(db, client, secret), 10),
                (lambda db: check_delivery(db, client, secret), 1800),
            ]
            if poll:
                tasks.append((poll, 60))
            for task, period in tasks:
                Thread(target=loop, args=(task, period), daemon=True).start()
        try:
            yield
        finally:
            stop.set()

    return lifespan
