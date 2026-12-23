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

from . import access, address, dialogue, jobs, ops, privacy, slots
from .recovery import append_customer, dispatch
from .tms import DemoTMS, TransportClient

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")


class Start(BaseModel):
    awb: str = Field(pattern=r"^[A-Za-z0-9_-]{1,80}$")
    tms_api_key: SecretStr = Field(min_length=1, max_length=512)


class Message(BaseModel):
    text: str = Field(min_length=1, max_length=1000)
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
    dsn=None, secret=None, enable_eval=None, transport=None, web_key=None, password=None
):
    app = FastAPI(title="Dellivery • NDR Rescue", docs_url=None, redoc_url=None)
    demo = DemoTMS()
    dsn = dsn or os.getenv("DATABASE_URL")
    secret = secret or os.getenv("APP_SECRET")
    if enable_eval is None:
        enable_eval = os.getenv("ENABLE_EVAL", "false").lower() == "true"
    if web_key is None:
        web_key = os.getenv("TMS_API_KEY", "").strip()

    ticket = access.install(
        app,
        secret,
        os.getenv("OPS_PASSWORD") if password is None else password,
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
                shipment = tms.get("/v1/shipments/" + awb).raise_for_status().json()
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
                        or shipment.get("status") != "NDR"
                    ):
                        replies = jobs.handoff(db, case)
                    else:
                        city = (shipment.get("address") or {}).get("city", "")
                        save_draft(db, chat, {"city": city})
                        replies = say(db, chat, dialogue.opening(lang, reason))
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

    def propose(db, c, kind, payload, parent=None):
        db.execute(
            """INSERT INTO actions(tenant_id,ndr_id,awb,conversation_id,kind,payload,replaces_action_id)
            VALUES (%s,%s,%s,%s,%s,%s,%s)""",
            (
                c["tenant_id"],
                c["ndr_id"],
                c["awb"],
                c["id"],
                kind,
                Jsonb(payload),
                parent,
            ),
        )
        db.execute(
            "UPDATE conversations SET state='awaiting_confirmation',resolved_at=NULL,outcome=NULL WHERE id=%s",
            (c["id"],),
        )
        event(db, c, "slot_proposed" if kind == "reattempt" else kind + "_proposed")
        return say(db, c["id"], dialogue.prompt(c["language"], kind, payload))

    def respond(db, c, text, code, available):
        """A new request can propose an action. Only the separate confirmation branch commits it."""
        chat, lang = c["id"], c["language"]
        kind = dialogue.intent(text)
        choice = slots.parse_slot(text, slots.today())
        if c["proposal_id"]:
            if (
                kind is None
                and not choice
                and not re.search(
                    r"\b(no|nahi|change|wrong|cancel|instead|not|different)\b|नहीं|இல்லை|\d",
                    text,
                    re.I,
                )
            ):
                return say(
                    db,
                    chat,
                    dialogue.prompt(lang, c["proposed_action"], c["pending_outcome"]),
                )
            db.execute(
                "UPDATE actions SET status='cancelled',completed_at=now() WHERE id=%s AND status='proposed'",
                (c["proposal_id"],),
            )
            db.execute("UPDATE conversations SET state='open' WHERE id=%s", (chat,))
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
        if c["state"] == "resolved" and (kind != "address" or c["outcome"] != "address"):
            return jobs.handoff(db, c)
        if c["proposed_action"] == "address" and re.fullmatch(r"no|nahi|नहीं|இல்லை", text, re.I):
            return say(db, chat, dialogue.line(lang, "address"))
        if kind == "rto":
            return propose(db, c, "rto", {"reason": "Customer confirmed return"})
        if kind == "prepaid" or (slots.yes(text) and c["reason_code"] == "COD_NOT_READY"):
            return propose(db, c, "prepaid", {"mode": "prepaid"})
        if choice:
            if not slots.allowed(choice[0], slots.today()):
                return say(db, chat, slots.reply(lang, 3))
            return propose(
                db,
                c,
                "reattempt",
                {
                    "date": choice[0].isoformat(),
                    "slot": choice[1],
                    "note": "Customer confirmed chat slot",
                },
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
            fields = address.collect(text, previous)
            save_draft(db, chat, fields)
            if (
                not code
                and fields.get("pincode")
                and fields["pincode"] == previous.get("pincode")
            ):
                code = fields["pincode"]
            if code and available is None:
                return jobs.handoff(db, c)
            if len(re.findall(r"(?<!\d)\d{5,6}(?!\d)", text)) > 1:
                return say(db, chat, dialogue.line(lang, "pin"))
            if code and not available:
                event(db, c, "pincode_rejected")
                return say(db, chat, dialogue.line(lang, "pin"))
            if not address.complete(fields) or not available or fields["pincode"] != code:
                return say(db, chat, dialogue.line(lang, "address"))
            old = db.execute(
                "SELECT id,payload FROM actions WHERE conversation_id=%s AND kind='address' AND status='succeeded' ORDER BY completed_at DESC LIMIT 1",
                (chat,),
            ).fetchone()
            if old and all(
                str(old[1][k]).casefold() == v.casefold() for k, v in fields.items()
            ):
                return say(db, chat, dialogue.line(lang, "already"))
            return propose(db, c, "address", fields, old[0] if old else None)
        if not re.fullmatch(r"(no|nahi|नहीं|இல்லை)[.! ]*", text, re.I):
            event(db, c, "redirect")
        return say(db, chat, dialogue.line(lang, "redirect"))

    def turn(chat, msg, evaluation=False):
        text = msg.text.strip()
        if not text or (msg.external_id is not None and not msg.external_id.strip()):
            raise HTTPException(422, "Enter a message and valid ID.")
        stop = dialogue.stop(text)
        with database() as db:
            c = fetch(
                db,
                "SELECT c.*,t.tms_key_ciphertext FROM conversations c JOIN tenants t USING(tenant_id) WHERE id=%s",
                (chat,),
            )
            if not c or c["tenant_id"].startswith("eval-") != evaluation:
                raise HTTPException(404, "Unknown chat.")
            tenant = c["tenant_id"]
            key = Fernet(secret).decrypt(bytes(c["tms_key_ciphertext"])).decode()
            # Never wait for a pincode HTTP call with a contact lock held.
            code = address.pin(text)
            available = False
            if (
                not stop
                and c["handled_by"] == "bot"
                and c["state"] not in ("closed", "opted_out", "processing")
                and not slots.yes(text)
            ):
                if (
                    not code
                    and c["address_draft"]
                    and (c["outcome"] == "address" or c["state"] != "resolved")
                ):
                    code = json.loads(Fernet(secret).decrypt(bytes(c["address_draft"]))).get(
                        "pincode", ""
                    )
                if code:
                    try:
                        with client(key, tenant) as api:
                            available = address.serviceable(api, code)
                    except (httpx.HTTPError, ValueError):
                        available = None
            with db.transaction():
                if not append_customer(
                    db, tenant, chat, "STOP" if stop else text, msg.external_id
                ):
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
                elif c["handled_by"] == "human" or c["state"] == "closed":
                    return []
                else:
                    lang = slots.language(text, c["language"])
                    if lang != c["language"]:
                        db.execute(
                            "UPDATE conversations SET language=%s WHERE id=%s",
                            (lang, chat),
                        )
                        c["language"] = lang
                    if c["state"] == "processing":
                        return say(db, chat, slots.reply(lang, 4))
                    if c["state"] == "resolved" and slots.yes(text):
                        return say(
                            db,
                            chat,
                            slots.reply(lang, 5)
                            if c["outcome"] == "reattempt"
                            else dialogue.line(lang, "already"),
                        )
                    if not (slots.yes(text) and c["proposal_id"]):
                        return respond(db, c, text, code, available)
                    kind, payload = c["proposed_action"], c["pending_outcome"]
                    if msg.proposal_id and msg.proposal_id != c["proposal_id"]:
                        return say(db, chat, dialogue.prompt(lang, kind, payload))
                    if kind == "reattempt" and not slots.allowed(
                        date.fromisoformat(payload["date"]), slots.today()
                    ):
                        db.execute(
                            "UPDATE actions SET status='cancelled',completed_at=now() WHERE id=%s",
                            (c["proposal_id"],),
                        )
                        db.execute("UPDATE conversations SET state='open' WHERE id=%s", (chat,))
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
                    if result == "uncertain":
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
                EXISTS(SELECT 1 FROM opt_outs o WHERE o.tenant_id=n.tenant_id AND o.phone_hash=n.phone_hash) stopped
                FROM conversation_context c JOIN ndr_events n USING(tenant_id,ndr_id,awb) WHERE c.id=%s""",
                (chat,),
            ).fetchone()
            if not row or (row["tenant_id"] != browse_tenant()):
                raise HTTPException(404, "Unknown chat.")
            tenant = row.pop("tenant_id")
            row["booking"] = cur.execute(
                """SELECT payload->>'date' AS day,payload->>'slot' AS slot FROM actions WHERE conversation_id=%s AND kind='reattempt' AND status='succeeded' ORDER BY completed_at DESC LIMIT 1""",
                (chat,),
            ).fetchone()
            row["timeline"] = cur.execute(
                """SELECT entry_type,description,actor,occurred_at FROM shipment_timeline WHERE tenant_id=%s AND awb=%s AND
                 (%s OR conversation_id=%s OR conversation_id IS NULL)
                 ORDER BY occurred_at,entry_type,entry_id""",
                (tenant, row["awb"], staff_view, chat),
            ).fetchall()
            if staff_view:
                for item in row["timeline"]:
                    if item["entry_type"] == "message":
                        item["description"] = privacy.safe_message(
                            item["description"],
                            item["actor"],
                            row["reason_code"] == "ADDRESS_ISSUE",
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
