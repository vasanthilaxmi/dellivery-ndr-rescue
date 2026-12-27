"""Staff actions are scoped to the browser tenant, never the evaluator's API key."""

import os
import re
from decimal import Decimal, ROUND_HALF_UP
from typing import Literal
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


LangCode = Literal["en", "hi", "hinglish", "ta"]
ActionCode = Literal["reattempt", "address", "prepaid", "rto"]


class BrandConfigPayload(BaseModel):
    tone: Literal["polite", "friendly", "formal"] = "polite"
    languages: list[LangCode] = Field(min_length=1, max_length=4)
    allowed_actions: list[ActionCode] = Field(max_length=4)


def install(app, database, tenant_for_web, history, ticket):
    @app.get("/api/ops")
    def cases():
        with database() as db, db.cursor(row_factory=dict_row) as cur:
            tenant = tenant_for_web()
            rows = cur.execute(
                """SELECT c.id,c.awb,c.brand,c.reason_code,c.language,c.handled_by,c.state,c.outcome,c.proposed_action,c.created_at,c.attempted_at,c.resolved_at,c.first_reply_at,
              EXISTS(SELECT 1 FROM opt_outs o WHERE o.tenant_id=n.tenant_id AND o.phone_hash=n.phone_hash) stopped,
              (SELECT max(sent_at) FROM messages m WHERE m.conversation_id=c.id) last_activity
              FROM conversation_context c JOIN ndr_events n USING(tenant_id,ndr_id,awb)
              WHERE c.tenant_id=%s ORDER BY last_activity DESC NULLS LAST,c.created_at DESC""",
                (tenant,),
            ).fetchall()
            metrics = cur.execute(
                """SELECT count(*) FILTER(WHERE EXISTS(SELECT 1 FROM messages m WHERE m.conversation_id=c.id AND sender IN ('ops','ai'))) contacted,
                 count(*) FILTER(WHERE c.first_reply_at IS NOT NULL) replied,
                 count(*) FILTER(WHERE EXISTS(SELECT 1 FROM actions a WHERE a.conversation_id=c.id AND a.kind='reattempt' AND a.status='succeeded')) booked,
                 count(*) FILTER(WHERE c.state='resolved') resolved,
                 count(*) FILTER(WHERE c.state='resolved' AND c.outcome='reattempt') reattempt,
                 count(*) FILTER(WHERE c.state='resolved' AND c.outcome='address') address,
                 count(*) FILTER(WHERE c.state='resolved' AND c.outcome='prepaid') prepaid,
                 count(*) FILTER(WHERE c.state='resolved' AND c.outcome='rto') rto,
                 count(*) FILTER(WHERE c.state IN ('open','awaiting_confirmation','processing') AND o.phone_hash IS NULL) pending,
                 count(*) FILTER(WHERE c.handled_by='human' AND c.state NOT IN ('closed','opted_out') AND o.phone_hash IS NULL) needs_review,
                 count(*) FILTER(WHERE c.state='processing') processing,
                 count(*) FILTER(WHERE c.handled_by='human') human,
                 count(*) FILTER(WHERE c.state='opted_out' OR o.phone_hash IS NOT NULL) opted_out,
                 count(distinct c.awb) eligible,
                 count(distinct c.awb) FILTER(WHERE c.state='resolved' AND c.outcome IN ('reattempt','address','prepaid')) actioned,
                 count(distinct r.awb) rescued,
                 round((percentile_cont(.5) within group(order by extract(epoch FROM c.resolved_at-c.attempted_at)/60))::numeric,1) AS minutes,
                 round((percentile_cont(.5) within group(order by extract(epoch FROM c.resolved_at-c.created_at)/60) FILTER (WHERE c.state='resolved' AND c.resolved_at >= c.created_at))::numeric,1) AS chat_minutes
                 FROM conversation_context c
                 JOIN ndr_events n ON n.tenant_id=c.tenant_id AND n.ndr_id=c.ndr_id AND n.awb=c.awb
                 LEFT JOIN opt_outs o ON o.tenant_id=n.tenant_id AND o.phone_hash=n.phone_hash
                 LEFT JOIN rescued_shipments r ON r.tenant_id=c.tenant_id AND r.awb=c.awb
                 WHERE c.tenant_id=%s""",
                (tenant,),
            ).fetchone()
            ai = cur.execute(
                """SELECT count(*) AS ai_calls,
                   coalesce(sum((details->>'input_tokens')::bigint + (details->>'output_tokens')::bigint), 0) AS ai_tokens,
                   round(coalesce(sum((details->>'cost_inr')::numeric), 0), 4) AS ai_cost_inr
                   FROM timeline_events WHERE tenant_id=%s AND event_type='llm_usage'""",
                (tenant,),
            ).fetchone()
            metrics["ai_calls"] = int(ai["ai_calls"])
            metrics["ai_tokens"] = int(ai["ai_tokens"])
            metrics["ai_cost_inr"] = float(ai["ai_cost_inr"])
            metrics["rate"] = (
                round(100 * metrics["rescued"] / metrics["eligible"], 1)
                if metrics["rescued"]
                else None
            )
            metrics["action_rate"] = (
                round(100 * metrics["actioned"] / metrics["eligible"], 1)
                if metrics["eligible"]
                else None
            )
            metrics["cost_per_rescue_inr"] = cost_per_rescue(metrics["rescued"])
            return {"cases": rows, "metrics": metrics}

    @app.get("/api/ops/brands")
    def list_brands():
        with database() as db, db.cursor(row_factory=dict_row) as cur:
            tenant = tenant_for_web()
            configured = cur.execute(
                """SELECT brand,tone,languages,allowed_actions FROM brand_config
                   WHERE tenant_id=%s ORDER BY brand""",
                (tenant,),
            ).fetchall()
            seen = cur.execute(
                """SELECT DISTINCT brand FROM ndr_events
                   WHERE tenant_id=%s AND brand IS NOT NULL AND btrim(brand) <> ''
                   ORDER BY brand""",
                (tenant,),
            ).fetchall()
            known = {row["brand"] for row in configured}
            return {
                "brands": configured,
                "discovered": [row["brand"] for row in seen if row["brand"] not in known],
            }

    @app.put("/api/ops/brands/{brand}")
    def save_brand(brand: str, data: BrandConfigPayload):
        name = brand.strip()
        if not name or len(name) > 80:
            raise HTTPException(422, "Enter a valid brand name (1–80 characters).")
        languages = list(dict.fromkeys(data.languages))
        actions = list(dict.fromkeys(data.allowed_actions))
        with database() as db, db.transaction():
            tenant = tenant_for_web()
            if not db.execute("SELECT 1 FROM tenants WHERE tenant_id=%s", (tenant,)).fetchone():
                raise HTTPException(409, "Open at least one case before configuring brands.")
            db.execute(
                """INSERT INTO brand_config(tenant_id,brand,tone,languages,allowed_actions)
                   VALUES (%s,%s,%s,%s,%s)
                   ON CONFLICT (tenant_id,brand) DO UPDATE
                   SET tone=excluded.tone,languages=excluded.languages,allowed_actions=excluded.allowed_actions""",
                (tenant, name, data.tone, languages, actions),
            )
            return {
                "brand": name,
                "tone": data.tone,
                "languages": languages,
                "allowed_actions": actions,
            }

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

    @app.post("/api/ops/{chat}/resume")
    def resume(chat: UUID):
        with database() as db, db.transaction():
            c = lock(db, chat)
            if c["state"] == "processing":
                raise HTTPException(409, "A write is in progress. Wait for verification.")
            if c["handled_by"] == "human":
                db.execute(
                    "UPDATE conversations SET handled_by='bot' WHERE id=%s",
                    (chat,),
                )
                jobs.audit(db, c, "returned_to_bot", "ops")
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
