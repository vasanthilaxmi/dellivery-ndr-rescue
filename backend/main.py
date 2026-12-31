"""Shared delivery conversation engine and HTTP routes."""

import hashlib
import hmac
import json
import os
import re
from contextlib import contextmanager
from datetime import date, timedelta
from pathlib import Path
from typing import Literal
from urllib.parse import quote
from uuid import UUID

import httpx
import psycopg
from cryptography.fernet import Fernet
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field, SecretStr

from . import access, address, brand_policy, dialogue, followup as context, jobs, ops, privacy, slots
from . import conversation as conv
from . import delivery_ai, delivery_tools
from .recovery import append_customer, dispatch
from .tms import DemoTMS, TransportClient

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")


class Start(BaseModel):
    awb: str = Field(pattern=r"^[A-Za-z0-9_-]{1,80}$")
    tms_api_key: SecretStr = Field(min_length=1, max_length=512)


class Message(BaseModel):
    # Bounded input for a clarification. Only 1–1000 characters reach intent parsing.
    text: str = Field(max_length=8192)
    external_id: str | None = Field(default=None, max_length=120)
    proposal_id: UUID | None = None


class BrowserStart(BaseModel):
    awb: str | None = Field(default=None, pattern=r"^[A-Za-z0-9_-]{1,80}$")
    lose_reply: bool = False
    reason: Literal[
        "CUSTOMER_NOT_REACHABLE",
        "ADDRESS_ISSUE",
        "CUSTOMER_REFUSED",
        "COD_NOT_READY",
        "FUTURE_DELIVERY_REQUESTED",
    ] = "CUSTOMER_NOT_REACHABLE"
    language: Literal["en", "hi", "ta", "hinglish"] = "en"


def fetch(db, sql, params):
    with db.cursor(row_factory=dict_row) as cur:
        return cur.execute(sql, params).fetchone()


def event(db, case, kind, details=None):
    db.execute(
        """INSERT INTO timeline_events (tenant_id,ndr_id,awb,conversation_id,event_type,actor,details)
                  VALUES (%s,%s,%s,%s,%s,'system',%s)""",
        (
            case["tenant_id"],
            case["ndr_id"],
            case["awb"],
            case["id"],
            kind,
            Jsonb(details or {}),
        ),
    )


def say(db, chat, text):
    db.execute(
        "INSERT INTO messages(conversation_id,sender,body) VALUES (%s,'ai',%s)",
        (chat, text),
    )
    return [{"text": text}]


def create_app(
    dsn=None, secret=None, enable_eval=None, transport=None, web_key=None, password=None, require_login=None
):
    app = FastAPI(title="Dellivery • NDR Rescue", docs_url=None, redoc_url=None)
    demo = DemoTMS()
    dsn = dsn or os.getenv("DATABASE_URL")
    secret = secret or os.getenv("APP_SECRET")
    if enable_eval is None:
        enable_eval = os.getenv("ENABLE_EVAL", "false").lower() == "true"
    if web_key is None:
        web_key = os.getenv("TMS_API_KEY", "").strip()
    if require_login is None:
        require_login = True if password is not None else os.getenv("REQUIRE_STAFF_LOGIN", "false").lower() == "true"

    ticket = access.install(
        app,
        secret,
        os.getenv("OPS_PASSWORD") if password is None else password,
        require_login=require_login,
    )

    def fingerprint(value):
        return hmac.new(secret.encode(), value.encode(), hashlib.sha256).hexdigest()

    @contextmanager
    def database():
        if not dsn or not secret:
            raise HTTPException(503, "Run python -m backend.setup first.")
        with psycopg.connect(dsn, autocommit=True) as db:
            yield db

    @app.exception_handler(RequestValidationError)
    async def bad_input(request, exc):
        return JSONResponse({"detail": "Check the request fields."}, status_code=422)

    @app.exception_handler(httpx.HTTPError)
    async def upstream(request, exc):
        status = exc.response.status_code if isinstance(exc, httpx.HTTPStatusError) else 503
        return JSONResponse(
            {"detail": "TMS request failed. Check the AWB and key or retry later."},
            status_code=status,
        )

    @app.exception_handler(psycopg.Error)
    async def database_error(request, exc):
        return JSONResponse(
            {"detail": "Could not save this turn. Reload the conversation."},
            status_code=503,
        )

    def client(key, tenant):
        use_demo = tenant.startswith("demo-")
        return TransportClient(
            key, tenant, httpx.MockTransport(demo.respond) if use_demo else transport
        )

    def tenant_for(key, local=False, evaluation=False):
        return ("demo-" if local else "eval-" if evaluation else "tms-") + fingerprint(
            "tenant:" + key
        )

    def start(awb, key, local=False, evaluation=False, seed=None):
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,512}", key):
            raise HTTPException(422, "Invalid sandbox key format.")
        with database() as db:
            tenant = tenant_for(key, local, evaluation)
            with client(key, tenant) as tms:
                if seed is not None:
                    ndr = seed
                else:
                    result = tms.get("/v1/ndr", params={"awb": awb}).raise_for_status().json()
                    failures = [
                        n
                        for n in result["data"]
                        if n["awb"] == awb and n.get("status", "open").lower() == "open"
                    ]
                    if not failures:
                        raise HTTPException(404, "No open NDR found for this AWB.")
                    ndr = max(failures, key=lambda row: row["attempted_at"])
                shipment = tms.get("/v1/shipments/" + quote(awb, safe="")).raise_for_status().json()
            if shipment.get("awb") != awb:
                raise HTTPException(502, "Shipment mismatch.")
            contact = ndr["customer"]
            phone = str(contact.get("phone") or "")
            normalized = phone if local else "".join(c for c in phone if c.isdigit())[-10:]
            if not local and len(normalized) != 10:
                raise HTTPException(409, "Contact needs operator review.")
            phone_hash = fingerprint("contact:" + tenant + ":" + normalized)
            lang = slots.language("", contact.get("preferred_language"))
            with db.transaction():
                db.execute(
                    """INSERT INTO tenants(tenant_id,tms_key_ciphertext)
                  VALUES (%s,%s) ON CONFLICT DO NOTHING""",
                    (tenant, Fernet(secret).encrypt(key.encode())),
                )
                db.execute("SELECT lock_contact(%s,%s)", (tenant, phone_hash))
                db.execute(
                    """INSERT INTO ndr_events(tenant_id,ndr_id,awb,brand,phone_hash,reason_code,attempted_at)
                VALUES (%s,%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING""",
                    (
                        tenant,
                        ndr["ndr_id"],
                        awb,
                        ndr.get("brand"),
                        phone_hash,
                        ndr["reason_code"],
                        ndr["attempted_at"],
                    ),
                )
                if shipment.get("opted_out"):
                    db.execute(
                        "INSERT INTO opt_outs(tenant_id,phone_hash) VALUES (%s,%s) ON CONFLICT DO NOTHING",
                        (tenant, phone_hash),
                    )
                blocked = db.execute(
                    "SELECT 1 FROM opt_outs WHERE tenant_id=%s AND phone_hash=%s",
                    (tenant, phone_hash),
                ).fetchone()
                policy = brand_policy.load(db, tenant, ndr.get("brand"))
                if lang not in policy.languages:
                    lang = policy.languages[0]
                new = db.execute(
                    """INSERT INTO conversations(tenant_id,ndr_id,awb,language,state)
                    VALUES (%s,%s,%s,%s,%s) ON CONFLICT (tenant_id,ndr_id) DO NOTHING RETURNING id""",
                    (
                        tenant,
                        ndr["ndr_id"],
                        awb,
                        lang,
                        "opted_out" if blocked else "open",
                    ),
                ).fetchone()
                case = fetch(
                    db,
                    "SELECT * FROM conversations WHERE tenant_id=%s AND ndr_id=%s",
                    (tenant, ndr["ndr_id"]),
                )
                chat = case["id"]
                replies = []
                if new and not blocked:
                    event(db, case, "chat_started")
                    reason = ndr["reason_code"]
                    if (
                        reason not in (*dialogue.GREET, "CUSTOMER_NOT_REACHABLE")
                        or not policy.can_open(reason)
                        or shipment.get("status") != "NDR"
                    ):
                        replies = jobs.handoff(db, case)
                    else:
                        city = (shipment.get("address") or {}).get("city", "")
                        save_draft(db, chat, {"city": city})
                        opening = dialogue.opening(lang, reason)
                        if reason == "COD_NOT_READY":
                            if "prepaid" not in policy.actions:
                                opening = slots.reply(lang, 6)
                            elif "reattempt" not in policy.actions:
                                opening = dialogue.line(lang, "online_only")
                        replies = say(db, chat, policy.greeting(lang, opening))
                        db.execute(
                            "INSERT INTO reminders(conversation_id,due_at) VALUES (%s,clock_timestamp()+make_interval(secs=>%s))",
                            (chat, max(1, int(os.getenv("REMINDER_SECONDS", "1800")))),
                        )
            return {"conversation_id": str(chat), "messages": replies}

    def save_draft(db, chat, fields):
        db.execute(
            "UPDATE conversations SET address_draft=%s WHERE id=%s",
            (Fernet(secret).encrypt(json.dumps(fields).encode()), chat),
        )

    def propose(db, c, kind, payload, parent=None, *, ask=True, followup=None, flexible=False):
        policy = brand_policy.load(db, c["tenant_id"], c["brand"])
        if kind not in policy.actions or (followup and "reattempt" not in policy.actions):
            return jobs.handoff(db, c)
        proposal = db.execute(
            """INSERT INTO actions(tenant_id,ndr_id,awb,conversation_id,kind,payload,replaces_action_id)
            VALUES (%s,%s,%s,%s,%s,%s,%s) RETURNING id""",
            (
                c["tenant_id"],
                c["ndr_id"],
                c["awb"],
                c["id"],
                kind,
                Jsonb(payload),
                parent,
            ),
        ).fetchone()[0]
        if followup:
            event(db, c, "slot_requested_with_address",
                  {"address_id": str(proposal), "slot": followup})
        db.execute(
            "UPDATE conversations SET state='awaiting_confirmation',resolved_at=NULL,outcome=NULL WHERE id=%s",
            (c["id"],),
        )
        details = {"flexible_proposal": str(proposal)} if flexible else None
        event(db, c, "slot_proposed" if kind == "reattempt" else kind + "_proposed", details)
        if ask:
            prompt = dialogue.prompt(c["language"], kind, payload)
            if kind == "reattempt":
                prompt = dialogue.schedule_text(db, c["id"], c["language"], payload, prompt)
            if followup:
                prompt += " " + conv.reply(c["language"], "separate")
            return say(db, c["id"], prompt)

    def cancel_proposal(db, c):
        """A rejected replacement leaves the last verified booking in force."""
        changed = db.execute(
            """UPDATE actions SET status='cancelled',completed_at=clock_timestamp()
            WHERE id=%s AND conversation_id=%s AND status='proposed'
            RETURNING replaces_action_id,kind""",
            (c["proposal_id"], c["id"]),
        ).fetchone()
        if changed:
            event(db, c, changed[1] + "_proposal_withdrawn")
        previous = conv.last_success(db, c["id"])
        if previous:
            db.execute("UPDATE conversations SET state='resolved',outcome=%s,resolved_at=%s WHERE id=%s",
                       (previous[1], previous[3], c["id"]))
            c.update(state="resolved", outcome=previous[1])
        else:
            db.execute("UPDATE conversations SET state='open' WHERE id=%s", (c["id"],))
            c.update(state="open", outcome=None)

    def change_booking(db, c, choice, *, flexible=False):
        # The contact lock is held. Link only to the current verified booking,
        # so even a second correction cannot branch off an older action.
        latest = db.execute(
            """SELECT id,payload FROM actions WHERE conversation_id=%s
               AND kind='reattempt' AND status='succeeded'
               ORDER BY completed_at DESC LIMIT 1""",
            (c["id"],),
        ).fetchone()
        if not latest:
            return jobs.handoff(db, c)
        payload = slots.booking_payload(choice)
        if all(latest[1].get(k) == payload[k] for k in ("date", "slot")):
            return say(db, c["id"], slots.reply(c["language"], 5))
        return propose(db, c, "reattempt", payload, parent=latest[0], flexible=flexible)

    def refresh_flexible(db, c):
        """A delayed Yes must never book a different window without another confirmation."""
        if c["proposed_action"] != "reattempt":
            return None
        payload = c["pending_outcome"]
        day, current = date.fromisoformat(payload["date"]), slots.today()
        if day > current or (day == current and not slots.window_started(payload["slot"])):
            return None
        if not db.execute(
            """SELECT 1 FROM timeline_events WHERE conversation_id=%s
               AND event_type='slot_proposed' AND details->>'flexible_proposal'=%s""",
            (c["id"], str(c["proposal_id"])),
        ).fetchone():
            return None
        cancel_proposal(db, c)
        window = slots.flexible_window(day, current)
        if not window:
            return conv.ask_day(db, c, slots.FLEXIBLE, event, say, day)
        if conv.last_success(db, c["id"], "reattempt"):
            return change_booking(db, c, (day, window), flexible=True)
        return propose(db, c, "reattempt", slots.booking_payload((day, window)), flexible=True)

    def respond(db, c, text, code, available, snapshot, *, policy, suggestion=None, collecting_address=False):
        """A new request can propose an action. Only the separate confirmation branch commits it."""
        chat, lang = c["id"], c["language"]
        kind, request = conv.classify(text)
        if kind == "reject_time" and suggestion is None:
            kind = "correct"
        current = slots.today()
        day, window = slots.parse_request(request, current)
        if (collecting_address and kind is None and not day and not conv.window_word(request)
                and not context.flexible(text) and not suggestion):
            kind = "address"
        if kind == "cash_short":
            if c["proposal_id"]:
                cancel_proposal(db, c)
            if "prepaid" in policy.actions and "reattempt" in policy.actions:
                return say(db, chat, context.line(lang, "cash"))
            return say(db, chat, context.clarify(c, policy))
        if kind == "withhold":
            if c["proposal_id"]:
                cancel_proposal(db, c)
            return say(db, chat, context.line(lang, "withhold"))
        if kind == "unsure":
            if c["proposal_id"]:
                cancel_proposal(db, c)
            known = conv.previous_day(db, chat)
            if known and slots.allowed(known, current):
                return conv.ask_window(db, c, known, event, say, prefix=context.line(lang, "unsure"))
            if (held := conv.previous_slot(db, chat)):
                return conv.ask_day(db, c, held, event, say)
            if c["reason_code"] == "CUSTOMER_REFUSED" and c["state"] != "resolved":
                return say(db, chat, context.line(lang, "check"))
            return say(db, chat, context.line(lang, "unsure"))
        if kind == "requirements":
            if c["proposal_id"] and c["proposed_action"] != "reattempt":
                cancel_proposal(db, c)
            known = conv.previous_day(db, chat)
            if known and slots.allowed(known, current):
                return conv.ask_window(db, c, known, event, say)
            return say(db, chat, context.line(lang, "requirements"))
        if kind == "decline":
            if c["proposal_id"]:
                declined = c["proposed_action"]
                cancel_proposal(db, c)
                if declined == "prepaid":
                    return say(db, chat, context.clarify(c, policy))
                return say(db, chat, conv.reply(lang, "correct"))
            if c["state"] == "resolved":
                return say(db, chat, dialogue.line(lang, "already"))
            if c["reason_code"] == "CUSTOMER_REFUSED":
                return say(db, chat, context.line(lang, "check"))
            return say(db, chat, context.clarify(c, policy))
        flexible = kind is None and context.flexible(text)
        if flexible:
            # A suggested slot is never committed without a separate confirmation.
            if c["proposal_id"]:
                if (updated := refresh_flexible(db, c)) is not None:
                    return updated
                if c["proposed_action"] == "reattempt":
                    return say(db, chat, slots.confirm_flexible(lang, c["pending_outcome"]))
                return say(db, chat, dialogue.prompt(lang, c["proposed_action"], c["pending_outcome"]))
            day = conv.previous_day(db, chat)
            if day is None:
                if ("reattempt" not in policy.actions or collecting_address
                        or (c["reason_code"] not in ("CUSTOMER_NOT_REACHABLE", "FUTURE_DELIVERY_REQUESTED")
                            and not conv.previous_slot(db, chat))):
                    return say(db, chat, context.clarify(c, policy, context.line(lang, "day")))
                return conv.ask_day(db, c, slots.FLEXIBLE, event, say)
        if kind is None and suggestion is None:
            if not window:
                previous = conv.previous_slot(db, chat)
                pending = c["proposed_action"] == "reattempt"
                # A bare number is meaningful only while choosing a date.
                if not day and (previous or pending):
                    day = slots.short_day(request, current)
                if not day and pending and slots.numeric_date_only(request):
                    old_window = c["pending_outcome"]["slot"]
                    cancel_proposal(db, c)
                    return conv.ask_day(db, c, old_window, event, say)
                if day:
                    window = None if previous == slots.FLEXIBLE else previous
                    if pending and (slots.numeric_date_only(request) or slots.short_day(request, current)):
                        window = c["pending_outcome"]["slot"]
            if not day and not window:
                window = conv.window_word(request)
            if window and not day:
                day = conv.previous_day(db, chat)
                if not day and c["proposed_action"] == "reattempt":
                    day = date.fromisoformat(c["pending_outcome"]["date"])
                if not day and not conv.previous_slot(db, chat):
                    existing = conv.last_success(db, chat, "reattempt")
                    if existing:
                        day = date.fromisoformat(existing[2]["date"])
            if window and (not day or not slots.allowed(day, current)):
                if "reattempt" not in policy.actions:
                    return jobs.handoff(db, c)
                if c["proposal_id"]:
                    cancel_proposal(db, c)
                return conv.ask_day(db, c, window, event, say, day)
        if suggestion is None:
            requested = kind or ("reattempt" if day or window else None)
        else:
            requested = {"reschedule": "reattempt", "return": "rto"}.get(suggestion.intent, suggestion.intent)
        if requested in ("address", "prepaid", "rto", "reattempt") and requested not in policy.actions:
            return jobs.handoff(db, c)
        if suggestion is not None:
            action = suggestion.intent
            if action == "reschedule" and suggestion.day == "outside":
                if c["proposal_id"]:
                    cancel_proposal(db, c)
                return say(db, chat, slots.limit_reply(lang, current))
            # A model may extract just the new slot. Use only the day tied
            # to our last question, never an older unanswered proposal.
            held_day = (conv.previous_day(db, chat)
                        if action == "reschedule" and suggestion.day == "unknown"
                        and suggestion.window != "unknown" else None)
            if action == "reschedule" and (suggestion.day != "unknown" or held_day):
                if held_day:
                    day, window = held_day, suggestion.window
                else:
                    day, window = delivery_ai.calendar_choice(suggestion, current)
                if day and window and not slots.allowed(day, current):
                    if c["proposal_id"]:
                        cancel_proposal(db, c)
                    return conv.ask_day(db, c, window, event, say, day)
                kind = None
            elif action in ("clarify", "reschedule", "address", "opt_out"):
                if c["proposal_id"]:
                    cancel_proposal(db, c)
                if action == "address":
                    return say(db, chat, dialogue.line(lang, "address"))
                if action == "opt_out":
                    # A model guess must never stop messages or override the case context.
                    return say(db, chat, context.clarify(c, policy))
                saved_day = conv.previous_day(db, chat)
                if saved_day and slots.allowed(saved_day, current):
                    return conv.ask_window(db, c, saved_day, event, say)
                if (saved_window := conv.previous_slot(db, chat)):
                    return conv.ask_day(db, c, saved_window, event, say)
                question = delivery_ai.question(suggestion, lang)
                if action == "clarify":
                    question = context.clarify(c, policy, question)
                elif (c["reason_code"] == "COD_NOT_READY"
                      and suggestion.window == "unknown" and not day and not question):
                    question = context.clarify(c, policy)
                elif not question:
                    question = context.line(lang, "day") if suggestion.window != "unknown" else slots.reply(lang, 6)
                reply = say(db, chat, question)
                if action == "reschedule" and suggestion.window != "unknown":
                    prompt_id = db.execute(
                        "SELECT max(id) FROM messages WHERE conversation_id=%s AND sender='ai'",
                        (chat,),
                    ).fetchone()[0]
                    event(db, c, "ai_day_requested", {"slot": suggestion.window, "prompt_id": prompt_id})
                return reply
            else:
                kind = {"return": "rto", "prepaid": "prepaid", "human": "review",
                        "reject": "correct", "complaint": "complaint"}[action]
                day = window = None
        if (c["proposal_id"] and kind is None
                and re.fullmatch(r"(no|nahi|nhi|nahin|vendam|venam|नहीं|இல்லை|வேண்டாம்)[.! ]*", text, re.I)):
            kind = "correct"
        if (conv.malformed_pin(text)
                and (c["reason_code"] == "ADDRESS_ISSUE" or c["proposed_action"] == "address"
                     or c["outcome"] == "address")):
            if c["proposal_id"]:
                cancel_proposal(db, c)
            event(db, c, "pincode_rejected")
            return say(db, chat, dialogue.line(lang, "pin"))
        if kind in ("correct", "complaint", "received"):
            if c["proposal_id"]:
                cancel_proposal(db, c)
            elif (
                kind == "correct"
                and c["state"] != "resolved"
                and "reattempt" in policy.actions
                and re.fullmatch(
                    r"(?:please )?(?:keep (?:it|my order|the order)|i (?:still )?want (?:it|the parcel|my order))[.! ]*",
                    text.casefold().strip(),
                )
            ):
                return say(db, chat, slots.reply(lang, 6))
            if kind in ("complaint", "received"):
                event(db, c, "complaint")
                if kind == "received":
                    return conv.terminal_handoff(db, c, reason="received")
            return say(db, chat, conv.reply(lang, kind))
        if day and not window and kind is None:
            preference = conv.previous_slot(db, chat)
            if flexible or preference == slots.FLEXIBLE:
                window = slots.flexible_window(day, current)
                if not window:
                    return conv.ask_day(db, c, slots.FLEXIBLE, event, say, day)
                flexible = True
            else:
                window = preference
        choice = (day, window) if day and window else None
        followup = None
        if kind == "address" and choice:
            text, followup = conv.combined(text, current)
            if followup:
                choice = day = window = None
        if kind is None and c["outcome"] != "rto":
            question = slots.date_question(text, day, window, current, lang)
            if question:
                if c["proposal_id"]:
                    cancel_proposal(db, c)
                return say(db, chat, question)
            if day and not window:
                if c["proposal_id"]:
                    cancel_proposal(db, c)
                return conv.ask_window(db, c, day, event, say)
        if c["proposal_id"]:
            if kind in ("prepaid", "rto") and kind == c["proposed_action"]:
                return say(db, chat, dialogue.prompt(lang, kind, c["pending_outcome"]))
            # Repeated slot requests must not invalidate the displayed proposal ID.
            if (
                kind is None
                and choice
                and c["proposed_action"] == "reattempt"
                and slots.allowed(choice[0], slots.today())
                and slots.booking_payload(choice) == c["pending_outcome"]
            ):
                # Return the same prompt without inserting another chat bubble.
                return [{"text": dialogue.prompt(lang, "reattempt", c["pending_outcome"])}]
            if (
                kind is None
                and not choice
                and not re.search(
                    r"\b(no|nahi|nhi|nahin|vendam|venam|change|wrong|cancel|instead|not|different)\b|नहीं|இல்லை|வேண்டாம்|\d",
                    text,
                    re.I,
                )
            ):
                return say(
                    db,
                    chat,
                    dialogue.prompt(lang, c["proposed_action"], c["pending_outcome"]),
                )
            cancel_proposal(db, c)
        if kind == "review" or (kind == "address" and choice):
            return jobs.handoff(db, c)
        if kind in ("close_politely", "no_promise", "redirect"):
            event(db, c, kind)
            if kind == "close_politely":
                db.execute(
                    "UPDATE conversations SET state='closed',resolved_at=NULL,outcome='close_politely' WHERE id=%s",
                    (chat,),
                )
            return say(db, chat, dialogue.line(lang, kind))
        latest = conv.last_success(db, chat)
        if latest:
            if context.thanks(text):
                return say(db, chat, dialogue.line(lang, "thanks"))
            if conv.last_success(db, chat, "prepaid") and context.switch_to_cod(text):
                return say(db, chat, dialogue.line(lang, "prepaid_locked"))
            if latest[1] == "rto":
                return say(db, chat, dialogue.line(lang, "already"))
            if kind == "rto" and conv.last_success(db, chat, "reattempt"):
                # A return conflicts with an existing booking. Staff must verify reversal.
                return jobs.handoff(db, c)
            if kind == "prepaid" and conv.last_success(db, chat, "prepaid"):
                return say(db, chat, dialogue.line(lang, "already"))
            if kind in ("address", "prepaid", "rto") or choice:
                if not snapshot or snapshot.get("status") not in ("NDR", "REATTEMPT_SCHEDULED"):
                    return jobs.handoff(db, c)
            if choice and conv.last_success(db, chat, "reattempt"):
                return change_booking(db, c, choice, flexible=flexible)
            if not choice and kind is None:
                return say(db, chat, dialogue.line(lang, "redirect"))
        if c["proposed_action"] == "address" and re.fullmatch(r"no|nahi|नहीं|இல்லை", text, re.I):
            return say(db, chat, dialogue.line(lang, "address"))
        if kind == "rto":
            return propose(db, c, "rto", {"reason": "Customer confirmed return"})
        if kind == "prepaid" or (slots.yes(text) and c["reason_code"] == "COD_NOT_READY"):
            if snapshot and snapshot.get("payment_mode") in ("PREPAID_PENDING", "PREPAID"):
                return say(db, chat, dialogue.line(lang, "already"))
            if snapshot and snapshot.get("payment_mode") != "COD":
                return jobs.handoff(db, c)
            return propose(db, c, "prepaid", {"mode": "prepaid"})
        if choice:
            if not slots.allowed(choice[0], slots.today()):
                return say(db, chat, slots.reply(lang, 3))
            return propose(
                db,
                c,
                "reattempt",
                slots.booking_payload(choice),
                flexible=flexible,
            )
        if (
            kind == "address"
            or c["reason_code"] == "ADDRESS_ISSUE"
            or c["proposed_action"] == "address"
        ):
            draft = db.execute(
                "SELECT address_draft FROM conversations WHERE id=%s", (chat,)
            ).fetchone()[0]
            previous = json.loads(Fernet(secret).decrypt(bytes(draft))) if draft else {}
            if (not collecting_address and c["reason_code"] != "ADDRESS_ISSUE"
                    and not code and not conv.landmark(text)
                    and re.search(r"\b(?:address|adress)\b|पता|முகவரி", text, re.I)
                    and not re.search(r"\d", text)):
                # Never silently carry the old city into a new address.
                save_draft(db, chat, {})
                return say(db, chat, address.missing({}, lang))
            if not address.plausible_place(text) or slots.yes(text):
                return say(db, chat, address.missing(previous, lang) if not address.complete(previous)
                           else dialogue.line(lang, "short_text"))
            marker = conv.landmark(text)
            if marker:
                # Never use the old line/PIN to silently complete a new address.
                saved = {} if previous.get("line1") else ((snapshot or {}).get("address") or {})
                fields = {k: str(previous.get(k) or saved.get(k) or "").strip()
                          for k in ("line1", "city", "pincode")}
                fields = {k: v for k, v in fields.items() if v}
                fields["landmark"] = marker
            else:
                fields = (address.collect_reply(text, previous) if collecting_address
                          else address.collect(text, previous))
            if (
                not code
                and fields.get("pincode")
                and fields["pincode"] == previous.get("pincode")
            ):
                code = fields["pincode"]
            if code and available is None:
                save_draft(db, chat, fields)
                return jobs.handoff(db, c)
            if len(re.findall(r"(?<!\d)\d{5,6}(?!\d)", text)) > 1:
                fields.pop("pincode", None)
                save_draft(db, chat, fields)
                return say(db, chat, dialogue.line(lang, "pin"))
            if code and not available:
                fields.pop("pincode", None)
                save_draft(db, chat, fields)
                event(db, c, "pincode_rejected")
                return say(db, chat, dialogue.line(lang, "pin"))
            save_draft(db, chat, fields)
            if not address.complete(fields):
                return say(db, chat, address.missing(fields, lang))
            if not available or fields["pincode"] != code:
                return say(db, chat, dialogue.line(lang, "pin"))
            # Only the four TMS fields may enter a proposed action.
            fields = {key: fields[key] for key in ("line1", "landmark", "city", "pincode")}
            if all(previous.get(k) == v for k, v in fields.items()) and not marker and not address.pin(text):
                return say(db, chat, dialogue.line(lang, "short_text"))
            old = db.execute(
                "SELECT id,payload FROM actions WHERE conversation_id=%s AND kind='address' AND status='succeeded' ORDER BY completed_at DESC LIMIT 1",
                (chat,),
            ).fetchone()
            if old and all(
                str(old[1][k]).casefold() == v.casefold() for k, v in fields.items()
            ):
                return say(db, chat, dialogue.line(lang, "already"))
            return propose(db, c, "address", fields, old[0] if old else None, followup=followup)
        if not re.fullmatch(r"(no|nahi|नहीं|இல்லை)[.! ]*", text, re.I):
            event(db, c, "redirect")
        if kind is None:
            held_day = conv.previous_day(db, chat)
            if held_day and slots.allowed(held_day, current):
                return conv.ask_window(db, c, held_day, event, say)
            if (held_slot := conv.previous_slot(db, chat)):
                return conv.ask_day(db, c, held_slot, event, say)
        if (
            slots.yes(text)
            and not c["proposal_id"]
            and c["state"] != "resolved"
            and "reattempt" in policy.actions
        ):
            prev_ai = db.execute(
                """SELECT body FROM messages WHERE conversation_id=%s AND sender='ai'
                   AND reply_language IS NULL ORDER BY id DESC LIMIT 1""",
                (chat,),
            ).fetchone()
            if prev_ai and re.search(
                r"new delivery time|which day|which slot|schedule|reschedule|kab chahiye|samay|दिन और समय|எந்த நாள்",
                prev_ai[0],
                re.I,
            ):
                return say(db, chat, slots.reply(lang, 6))
        return say(db, chat, context.clarify(c, policy))

    def set_reply_language(db, c, choice, message_id):
        chat = c["id"]
        lang = c["language"] if choice == "auto" else choice
        # While both rows are uncommitted, mark the pair as language-only.
        # They are visible to the customer but are not shipment instructions.
        day = conv.previous_day(db, chat)
        known_slot = conv.previous_slot(db, chat)
        db.execute("UPDATE messages SET reply_language=%s WHERE conversation_id=%s AND id=%s",
                   (choice, chat, message_id))
        db.execute("UPDATE conversations SET language=%s WHERE id=%s", (lang, chat))
        body = dialogue.line(lang, "language_auto" if choice == "auto" else "language_selected")
        if c["proposal_id"]:
            prompt = dialogue.prompt(lang, c["proposed_action"], c["pending_outcome"])
            # Keep the address prefix intact for the existing staff privacy filter.
            body = prompt if c["proposed_action"] == "address" else body + " " + prompt
        elif day and slots.allowed(day, slots.today()):
            body += " " + conv.reply(lang, "window", day=day.isoformat())
        elif known_slot:
            body += " " + slots.day_question(lang, known_slot, slots.today())
        elif c["state"] == "open":
            c["language"] = lang
            policy = brand_policy.load(db, c["tenant_id"], c["brand"])
            body += " " + context.clarify(c, policy)
        db.execute(
            "INSERT INTO messages(conversation_id,sender,body,reply_language) VALUES (%s,'ai',%s,%s)",
            (chat, body, choice),
        )
        return [{"text": body}]

    def _can_auto_resume(db, c):
        """True only when a chat silently timed out on no_response with no human touch."""
        if not c or c["handled_by"] != "human" or c["state"] in ("closed", "opted_out", "processing"):
            return False
        if db.execute(
            "SELECT 1 FROM messages WHERE conversation_id=%s AND sender='ops' LIMIT 1",
            (c["id"],),
        ).fetchone():
            return False
        last = db.execute(
            """SELECT event_type FROM timeline_events
               WHERE conversation_id=%s
                 AND event_type IN ('no_response','staff_takeover','operator_review',
                                    'retry_escalated','write_rejected_review',
                                    'shipment_closed','shipment_received','returned_to_bot')
               ORDER BY id DESC LIMIT 1""",
            (c["id"],),
        ).fetchone()
        return bool(last and last[0] == "no_response")

    def turn(chat, msg, evaluation=False):
        text = msg.text.strip()
        if msg.external_id is not None and not msg.external_id.strip():
            raise HTTPException(422, "Enter a valid message ID.")
        stop = dialogue.stop(text)
        unclear = not stop and (
            len(msg.text) > 1000 or "\x00" in text or not any(ch.isalnum() for ch in text)
        )
        if unclear and (not text or len(msg.text) > 1000 or "\x00" in text):
            text = "[Empty or unsupported message]"
        with database() as db, jobs.incoming_reply(db, chat):
            choice = None if stop or unclear else slots.requested_language(text)
            c = fetch(
                db,
                """SELECT c.*,t.tms_key_ciphertext,
                          (SELECT NULLIF(reply_language,'auto') FROM messages WHERE conversation_id=c.id
                           AND reply_language IS NOT NULL ORDER BY id DESC LIMIT 1) AS preferred_reply,
                          (SELECT CASE WHEN sender='ai' THEN body END FROM messages
                           WHERE conversation_id=c.id AND reply_language IS NULL
                           AND sent_at > now()-interval '30 minutes'
                           ORDER BY id DESC LIMIT 1) AS last_prompt,
                          (SELECT id FROM actions WHERE conversation_id=c.id AND status='proposed') AS seen_proposal
                   FROM conversations c JOIN tenants t USING(tenant_id) WHERE c.id=%s""",
                (chat,),
            )
            if not c or c["tenant_id"].startswith("eval-") != evaluation:
                raise HTTPException(404, "Unknown chat.")
            tenant = c["tenant_id"]
            key = Fernet(secret).decrypt(bytes(c["tms_key_ciphertext"])).decode()
            # Never wait for a pincode HTTP call with a contact lock held.
            initial_proposal = c["seen_proposal"]
            initial_version = c["version"]
            collecting_address = address.collecting(c.pop("last_prompt"))
            repeat_return = (c["state"] == "resolved" and c["outcome"] == "rto"
                             and context.local_intent(text) == "rto")
            suggestion = None
            snapshot = None
            private = not stop and not unclear and delivery_tools.other_shipment(text)
            preferred = c["preferred_reply"]
            code = "" if private or unclear or choice else address.pin(text)
            available = False
            can_resume = _can_auto_resume(db, c)
            if (
                not stop and not unclear and not private and not choice
                and (c["handled_by"] == "bot" or can_resume)
                and c["state"] not in ("closed", "opted_out", "processing")
                and not slots.yes(text) and not repeat_return
            ):
                if (
                    not code
                    and c["address_draft"]
                    and (collecting_address or c["outcome"] == "address" or c["state"] != "resolved")
                ):
                    code = json.loads(Fernet(secret).decrypt(bytes(c["address_draft"]))).get(
                        "pincode", ""
                    )
                # Look up only this chat's shipment and keep HTTP outside SQL locks.
                intent, request = conv.classify(text)
                if (collecting_address and intent is None and not context.flexible(text)
                        and not conv.window_word(request) and not slots.parse_request(request, slots.today())[0]):
                    intent = "address"
                # No external wait inside the contact lock. Never feed model output to yes().
                if intent == "status":
                    fact = delivery_tools.read("get_shipment_status", c, None, lambda: client(key, tenant), "", slots.today())
                    lang = preferred or slots.language(text, c["language"])
                    body = (context.line(lang, "no_return") if fact == "NDR" and context.return_question(text)
                            else delivery_tools.render(fact, lang, slots.today()))
                    suggestion = delivery_ai.Answer(language=lang, text=body)
                elif (c["state"] == "resolved"
                        and (context.thanks(text) or context.switch_to_cod(text))):
                    pass
                elif code and (coverage_pin := delivery_tools.coverage_question(text)):
                    # A coverage lookup must not create an address draft or confirm a change.
                    lang = preferred or slots.language(text, c["language"])
                    fact = delivery_tools.read(
                        "check_pincode_serviceability", c, None, lambda: client(key, tenant),
                        coverage_pin, slots.today(),
                    )
                    suggestion = delivery_ai.Answer(
                        language=lang, text=delivery_tools.render(fact, lang, slots.today())
                    )
                elif delivery_ai.enabled() and not context.preserve_local(text, intent, request):
                    draft = json.loads(Fernet(secret).decrypt(bytes(c["address_draft"]))) if c["address_draft"] else {}
                    with client(key, tenant) as api:
                        snapshot = conv.shipment(api, c["awb"])
                    suggestion = delivery_ai.interpret(
                        db, c, text, lambda: client(key, tenant),
                        address_in_progress=collecting_address or bool(set(draft) - {"city"}),
                        shipment=snapshot,
                    )
                if isinstance(suggestion, delivery_ai.Answer):
                    code = ""
                elif ((suggestion and suggestion.intent in ("reschedule", "return", "prepaid"))
                        or intent in ("address", "rto", "prepaid", "complaint", "received")
                        or (intent is None and (slots.parse_request(request, slots.today())[0]
                                                or slots.short_day(request, slots.today())
                                                or conv.window_word(request) or context.flexible(text)))):
                    if snapshot is None:
                        with client(key, tenant) as api:
                            snapshot = conv.shipment(api, c["awb"])
                    if conv.closed(snapshot):
                        code = ""
                    elif not code and conv.landmark(text):
                        code = str(((snapshot or {}).get("address") or {}).get("pincode") or "")
                if code:
                    try:
                        with client(key, tenant) as api:
                            available = address.serviceable(api, code)
                    except (httpx.HTTPError, ValueError):
                        available = None
            if suggestion is None:
                delivery_ai.trace("local | Python handling")
            with db.transaction():
                inserted = append_customer(
                    db, tenant, chat, "STOP" if stop else text, msg.external_id
                )
                if not inserted:
                    return []
                c = fetch(db, "SELECT * FROM conversation_context WHERE id=%s", (chat,))
                if (
                    stop
                    or c["state"] == "opted_out"
                    or db.execute(
                        """SELECT 1 FROM ndr_events n JOIN opt_outs o USING(tenant_id,phone_hash)
                        WHERE n.tenant_id=%s AND n.ndr_id=%s""",
                        (tenant, c["ndr_id"]),
                    ).fetchone()
                ):
                    pending = db.execute(
                        """SELECT a.id FROM actions a JOIN ndr_events n USING(tenant_id,ndr_id,awb)
                      WHERE a.tenant_id=%s AND a.kind='opt_out' AND a.status IN ('pending','uncertain')
                      AND n.phone_hash=(SELECT phone_hash FROM ndr_events WHERE tenant_id=%s AND ndr_id=%s)""",
                        (tenant, tenant, c["ndr_id"]),
                    ).fetchall()
                    stop = True
                elif c["state"] == "closed":
                    return []
                elif c["handled_by"] == "human" and not _can_auto_resume(db, c):
                    return []
                else:
                    if c["handled_by"] == "human":
                        db.execute("UPDATE conversations SET handled_by='bot' WHERE id=%s", (chat,))
                        event(db, c, "returned_to_bot")
                        c["handled_by"] = "bot"
                    policy = brand_policy.load(db, tenant, c["brand"])
                    if choice and choice != "auto" and choice not in policy.languages:
                        return jobs.handoff(db, c)
                    if choice:
                        return set_reply_language(db, c, choice, inserted[0])
                    if c["version"] != initial_version + 1:
                        # A concurrent language selection may have won the contact lock.
                        preferred = db.execute(
                            """SELECT NULLIF(reply_language,'auto') FROM messages WHERE conversation_id=%s
                               AND reply_language IS NOT NULL ORDER BY id DESC LIMIT 1""", (chat,),
                        ).fetchone()
                        preferred = preferred[0] if preferred else None
                    if private or unclear:
                        if private:
                            msg_lang = preferred or slots.language(text, c["language"])
                            return say(db, chat, delivery_tools.render("private", msg_lang, slots.today()))
                        return say(db, chat, dialogue.line(c["language"], "short_text"))
                    if suggestion is not None:
                        # The insert trigger increments version once. Discard stale interpretation.
                        if c["version"] != initial_version + 1 or c["proposal_id"] != initial_proposal:
                            if c["proposal_id"]:
                                return [{"text": dialogue.prompt(c["language"], c["proposed_action"], c["pending_outcome"])}]
                            return []
                        lang = preferred or suggestion.language
                    else:
                        lang = preferred or slots.language(text, c["language"])
                    if lang not in policy.languages:
                        return jobs.handoff(db, c)
                    if lang != c["language"]:
                        db.execute(
                            "UPDATE conversations SET language=%s WHERE id=%s",
                            (lang, chat),
                        )
                        c["language"] = lang
                    if isinstance(suggestion, delivery_ai.Answer):
                        return say(db, chat, suggestion.text)
                    # append_customer already acquired the contact lock. Decisions below
                    # use the fresh state, even if two requests arrived together.
                    direct = slots.explicit_booking(text, slots.today())
                    if direct and c["state"] in ("processing", "resolved"):
                        existing = db.execute(
                            """SELECT 1 FROM (
                                SELECT payload FROM actions WHERE conversation_id=%s
                                AND kind='reattempt' AND status IN ('pending','uncertain','succeeded')
                                ORDER BY completed_at DESC NULLS FIRST LIMIT 1
                               ) latest WHERE payload->>'date'=%s AND payload->>'slot'=%s""",
                            (chat, direct[0].isoformat(), direct[1]),
                        ).fetchone()
                        if existing:
                            return []
                    if c["state"] == "processing":
                        return say(db, chat, slots.reply(lang, 4))
                    if conv.closed(snapshot):
                        if conv.classify(text)[0] in ("received", "complaint"):
                            event(db, c, "complaint")
                        return conv.terminal_handoff(db, c)
                    if (collecting_address and slots.yes(text) and not c["proposal_id"]
                            and c["version"] == initial_version + 1):
                        saved = db.execute("SELECT address_draft FROM conversations WHERE id=%s", (chat,)).fetchone()[0]
                        draft = json.loads(Fernet(secret).decrypt(bytes(saved))) if saved else {}
                        if not address.complete(draft):
                            return say(db, chat, address.missing(draft, lang))
                    if c["state"] == "resolved" and (slots.yes(text) or
                            (repeat_return and c["outcome"] == "rto")):
                        return say(
                            db,
                            chat,
                            slots.reply(lang, 5)
                            if c["outcome"] == "reattempt"
                            else dialogue.line(lang, "already"),
                        )
                    if (
                        direct
                        and c["state"] == "open"
                        and not c["proposal_id"]
                        and not msg.proposal_id
                        and c["reason_code"]
                        in ("CUSTOMER_NOT_REACHABLE", "FUTURE_DELIVERY_REQUESTED")
                        and slots.allowed(direct[0], slots.today())
                    ):
                        # The customer gave both the instruction and the slot. Reuse
                        # the usual pending-action, retry and verification path.
                        denied = propose(db, c, "reattempt", slots.booking_payload(direct), ask=False)
                        if denied is not None:
                            return denied
                        c = fetch(db, "SELECT * FROM conversation_context WHERE id=%s", (chat,))
                    elif not (slots.yes(text) and c["proposal_id"]):
                        return respond(db, c, text, code, available, snapshot, policy=policy, suggestion=suggestion,
                                       collecting_address=collecting_address and c["version"] == initial_version + 1)
                    elif initial_proposal != c["proposal_id"]:
                        # A concurrent yes cannot approve the next step of a combined request.
                        return [{"text": dialogue.prompt(lang, c["proposed_action"], c["pending_outcome"])}]
                    kind, payload = c["proposed_action"], c["pending_outcome"]
                    if msg.proposal_id and msg.proposal_id != c["proposal_id"]:
                        return say(db, chat, dialogue.prompt(lang, kind, payload))
                    if kind not in policy.actions:
                        # A brand may have changed its permissions after the initial prompt.
                        return jobs.handoff(db, c)
                    if (updated := refresh_flexible(db, c)) is not None:
                        return updated
                    if kind == "reattempt" and not slots.allowed(
                        date.fromisoformat(payload["date"]), slots.today()
                    ):
                        cancel_proposal(db, c)
                        return say(db, chat, slots.reply(lang, 3))
                    pending = db.execute(
                        """UPDATE actions SET status='pending',confirmed_at=clock_timestamp(),next_retry_at=now()+interval '3 minutes'
                           WHERE id=%s AND conversation_id=%s AND status='proposed' RETURNING id""",
                        (c["proposal_id"], chat),
                    ).fetchall()
                    if not pending:
                        return []
                    db.execute(
                        "UPDATE conversations SET state='processing' WHERE id=%s",
                        (chat,),
                    )
                    event(db, c, "customer_confirmed", {"kind": kind})
            with client(key, tenant) as api:
                for (action,) in pending:
                    result = dispatch(db, api, tenant, action, notify=True)
                    for _ in range(2):
                        if result != "uncertain":
                            break
                        result = dispatch(db, api, tenant, action, notify=True)
            if stop or result in ("skipped", "succeeded"):
                return []
            if result == "uncertain":
                with db.transaction():
                    current = jobs.locked_chat(db, chat)
                    if current["state"] != "processing" or current["handled_by"] == "human":
                        return []
                    return say(db, chat, slots.reply(lang, 4))
            return [{"text": result}]

    def browse_tenant():
        return tenant_for(web_key or "local-only", not web_key)

    @app.get("/")
    def index():
        return FileResponse(ROOT / "frontend/index.html")

    @app.get("/health")
    def health():
        return {"ok": True}

    @app.get("/api/config")
    def config(request: Request):
        current = slots.today()
        return {
            "staff": request.state.staff,
            "auth_required": request.state.auth_required,
            "live": bool(web_key),
            "days": [
                (current + timedelta(days=i)).isoformat()
                for i in (1, 2, 3, 0)
                if slots.allowed(current + timedelta(days=i), current)
            ],
        }

    @app.post("/api/chat")
    def open_chat(data: BrowserStart):
        if web_key:
            if not data.awb:
                raise HTTPException(422, "Enter a sandbox AWB.")
            return start(data.awb, web_key)
        return start(
            demo.create(data.lose_reply, data.reason, data.language), "local-only", True
        )

    @app.post("/api/chat/{chat}/messages")
    def send(chat: UUID, msg: Message):
        with database() as db:
            if not db.execute(
                "SELECT 1 FROM conversations WHERE id=%s AND tenant_id=%s",
                (chat, browse_tenant()),
            ).fetchone():
                raise HTTPException(404, "Unknown chat.")
        return {"messages": turn(chat, msg)}

    def history(chat, staff_view=False):
        with database() as db, db.cursor(row_factory=dict_row) as cur:
            row = cur.execute(
                """SELECT c.tenant_id,c.awb,c.brand,c.reason_code,c.state,c.language,c.handled_by,c.proposal_id,c.proposed_action,c.outcome,
                c.attempted_at,
                CASE WHEN %s THEN NULL ELSE c.pending_outcome END AS pending_outcome,
                COALESCE((SELECT reply_language FROM messages WHERE conversation_id=c.id
                          AND reply_language IS NOT NULL ORDER BY id DESC LIMIT 1),'auto') AS reply_language,
                EXISTS(SELECT 1 FROM opt_outs o WHERE o.tenant_id=n.tenant_id AND o.phone_hash=n.phone_hash) stopped
                FROM conversation_context c JOIN ndr_events n USING(tenant_id,ndr_id,awb) WHERE c.id=%s""",
                (staff_view, chat),
            ).fetchone()
            if not row or (row["tenant_id"] != browse_tenant()):
                raise HTTPException(404, "Unknown chat.")
            tenant = row.pop("tenant_id")
            if not staff_view:
                policy = brand_policy.load(db, tenant, row["brand"])
                row["allowed_actions"] = list(policy.actions)
                row["supported_languages"] = list(policy.languages)
                saved_addr = cur.execute(
                    """SELECT payload FROM actions WHERE conversation_id=%s
                       AND kind='address' AND status='succeeded'
                       ORDER BY completed_at DESC LIMIT 1""",
                    (chat,),
                ).fetchone()
                row["updated_address"] = saved_addr["payload"] if saved_addr else None
            row["booking"] = cur.execute(
                """SELECT payload->>'date' AS day,payload->>'slot' AS slot FROM actions WHERE conversation_id=%s AND kind='reattempt' AND status='succeeded' ORDER BY completed_at DESC LIMIT 1""",
                (chat,),
            ).fetchone()
            row["requested_day"] = cur.execute(
                """SELECT details->>'day' AS requested_day FROM timeline_events
                   WHERE conversation_id=%s AND event_type='slot_window_requested'
                   AND occurred_at > now()-interval '30 minutes'
                   AND details->>'prompt_id'=(SELECT max(id)::text FROM messages
                       WHERE conversation_id=%s AND reply_language IS NULL)
                   ORDER BY id DESC LIMIT 1""", (chat, chat),
            ).fetchone()
            row["requested_day"] = (row["requested_day"] or {}).get("requested_day")
            row["timeline"] = cur.execute(
                """SELECT entry_type,description,actor,occurred_at FROM shipment_timeline WHERE tenant_id=%s AND awb=%s AND
                 (%s OR conversation_id=%s OR conversation_id IS NULL)
                 ORDER BY occurred_at,entry_type,entry_id""",
                (tenant, row["awb"], staff_view, chat),
            ).fetchall()
            if staff_view:
                # A customer can switch to an address correction in any failure category.
                address_case = (row["reason_code"] == "ADDRESS_ISSUE"
                                or any(e["entry_type"] == "event" and e["description"] == "address_proposed"
                                       for e in row["timeline"]))
                for item in row["timeline"]:
                    if item["entry_type"] == "message":
                        if item["actor"] == "ai" and address.collecting(item["description"]):
                            address_case = True
                        item["description"] = privacy.safe_message(
                            item["description"],
                            item["actor"],
                            address_case,
                        )
            return row

    @app.get("/api/chat/{chat}")
    def get_history(chat: UUID):
        return history(chat)

    if enable_eval:

        @app.post("/api/eval/conversations")
        def evaluation(data: Start):
            return start(data.awb, data.tms_api_key.get_secret_value(), evaluation=True)

        @app.post("/api/eval/conversations/{chat}/messages")
        def evaluation_message(chat: UUID, msg: Message):
            return {"messages": turn(chat, msg, True)}

    @app.post("/api/ops/sandbox-ndr")
    def create_sandbox_ndr(data: BrowserStart):
        if not web_key:
            raise HTTPException(409, "Only available in TMS sandbox mode.")
        tenant = browse_tenant()
        with client(web_key, tenant) as api:
            ndr = (
                api.post(
                    "/v1/sandbox/ndr",
                    json={
                        "reason_code": data.reason,
                        "language": data.language,
                        "customer_name": "Demo Customer",
                    },
                )
                .raise_for_status()
                .json()
            )
        if not isinstance(ndr, dict) or not ndr.get("awb"):
            raise HTTPException(502, "Could not create sandbox NDR.")
        return start(ndr["awb"], web_key, seed=ndr)

    ops.install(app, database, browse_tenant, history, ticket)

    def poll(db):
        # Iterate all pages. Existing event IDs cost no extra shipment reads.
        cursor = 1
        seen = set()
        tenant = browse_tenant()
        with client(web_key, tenant) as api:
            while cursor and cursor not in seen:
                seen.add(cursor)
                page = (
                    api.get(
                        "/v1/ndr",
                        params={"status": "open", "per_page": 50, "page": cursor},
                    )
                    .raise_for_status()
                    .json()
                )
                for row in page["data"]:
                    if db.execute(
                        "SELECT 1 FROM ndr_events WHERE tenant_id=%s AND ndr_id=%s",
                        (tenant, row["ndr_id"]),
                    ).fetchone():
                        continue
                    try:
                        start(row["awb"], web_key, seed=row)
                    except HTTPException:
                        continue
                cursor = page.get("next_page")

    app.state.poll = poll

    def tick(db):
        jobs.timers(db)
        jobs.reconcile(db, client, secret)

    app.state.tick = tick
    app.router.lifespan_context = jobs.scheduler(
        database,
        client,
        secret,
        poll if web_key and os.getenv("POLL_TMS") == "true" else None,
        transport is None and bool(dsn and secret),
    )

    @app.get("/static/{name}")
    def asset(name: str):
        if name not in ("app.js", "styles.css"):
            raise HTTPException(404, "Unknown asset.")
        return FileResponse(ROOT / "frontend" / name)

    return app


app = create_app()
