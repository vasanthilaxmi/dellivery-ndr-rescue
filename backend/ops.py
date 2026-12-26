"""Staff actions are scoped to the browser tenant, never the evaluator's API key."""

import os
import re
from decimal import Decimal, ROUND_HALF_UP
from uuid import UUID

from fastapi import HTTPException
from psycopg.rows import dict_row
from pydantic import BaseModel, Field

from . import dialogue, jobs


def cost_per_rescue(rescued):
    """Manually supplied all-in INR spend for the same staff tenant and pilot period."""
    value = os.getenv("PILOT_COST_INR", "").strip()
    if not rescued or not re.fullmatch(r"[0-9]{1,12}(?:[.][0-9]{1,2})?", value):
        return None
    return float((Decimal(value) / rescued).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


class Reply(BaseModel):
    text: str = Field(min_length=1, max_length=500)


def install(app, database, tenant_for_web, history, ticket):
    @app.get("/api/ops")
    def cases():
        with database() as db, db.cursor(row_factory=dict_row) as cur:
            tenant = tenant_for_web()
            rows = cur.execute(
                """SELECT c.id,c.awb,c.brand,c.reason_code,c.language,c.handled_by,c.state,c.outcome,c.created_at,c.first_reply_at,
              EXISTS(SELECT 1 FROM opt_outs o WHERE o.tenant_id=n.tenant_id AND o.phone_hash=n.phone_hash) stopped,
              (SELECT max(sent_at) FROM messages m WHERE m.conversation_id=c.id) last_activity
              FROM conversation_context c JOIN ndr_events n USING(tenant_id,ndr_id,awb)
              WHERE c.tenant_id=%s ORDER BY last_activity DESC NULLS LAST,c.created_at DESC""",
                (tenant,),
            ).fetchall()
            metrics = cur.execute(
                """SELECT count(*) FILTER(WHERE EXISTS(SELECT 1 FROM messages m WHERE m.conversation_id=c.id AND sender IN ('ops','ai'))) contacted,
                 count(*) FILTER(WHERE c.state='resolved') resolved,count(distinct c.awb) eligible,
                 count(distinct r.awb) rescued,round((percentile_cont(.5) within group(order by extract(epoch FROM c.resolved_at-c.attempted_at)/60))::numeric,1) AS minutes
                 FROM conversation_context c LEFT JOIN rescued_shipments r USING(tenant_id,awb)
                 WHERE c.tenant_id=%s""",
                (tenant,),
            ).fetchone()
            metrics["rate"] = (
                round(100 * metrics["rescued"] / metrics["eligible"], 1)
                if metrics["rescued"]
                else None
            )
            metrics["cost_per_rescue_inr"] = cost_per_rescue(metrics["rescued"])
            return {"cases": rows, "metrics": metrics}

    @app.get("/api/ops/{chat}")
    def case(chat: UUID):
        return history(chat, True)

    @app.post("/api/ops/{chat}/invite")
    def invite(chat: UUID):
        with database() as db, db.transaction():
            lock(db, chat)
            return {"ticket": ticket(db, chat)}

    def lock(db, chat):
        c = jobs.locked_chat(db, chat)
        if not c or c["tenant_id"] != tenant_for_web():
            raise HTTPException(404, "Unknown case.")
        if (
            c["state"] in ("opted_out", "closed")
            or db.execute(
                """SELECT 1 FROM ndr_events n JOIN opt_outs o USING(tenant_id,phone_hash)
            WHERE n.tenant_id=%s AND n.ndr_id=%s""",
                (c["tenant_id"], c["ndr_id"]),
            ).fetchone()
        ):
            raise HTTPException(409, "Messaging closed.")
        return c

    @app.post("/api/ops/{chat}/takeover")
    def take(chat: UUID):
        with database() as db, db.transaction():
            c = lock(db, chat)
            if c["state"] == "processing":
                raise HTTPException(409, "A write is in progress. Wait for verification.")
            jobs.handoff(db, c, "staff_takeover", True, "ops")
            return {"ok": True}

    @app.post("/api/ops/{chat}/reply")
    def reply(chat: UUID, data: Reply):
        text = data.text.strip()
        if dialogue.stop(text):
            raise HTTPException(422, "Only a customer can opt out from their private chat.")
        if (
            not text
            or dialogue.intent(text) in ("no_promise", "close_politely")
            or re.search(r"free\s*(?:shipping|delivery)|https?://|\d{5,}|मुफ़्त|இலவச", text, re.I)
        ):
            raise HTTPException(
                422,
                "Send a delivery-related message without offers, links or contact details.",
            )
        with database() as db, db.transaction():
            c = lock(db, chat)
            if c["handled_by"] != "human":
                raise HTTPException(409, "Take over the case first.")
            db.execute(
                "INSERT INTO messages(conversation_id,sender,body) VALUES (%s,'ops',%s)",
                (chat, text),
            )
            return {"ok": True}
