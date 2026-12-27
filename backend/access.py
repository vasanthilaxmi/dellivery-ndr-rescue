"""Staff session and per-chat invitation. Evaluation clients always supply their own key."""

import hashlib
import hmac
import os
import secrets
import time
from collections import deque
from threading import Lock

from cryptography.fernet import Fernet, InvalidToken
from fastapi import HTTPException, Request, Response
from pydantic import BaseModel, Field, SecretStr


class Login(BaseModel):
    password: SecretStr = Field(min_length=1, max_length=256)


def install(app, secret, password, require_login=True):
    production = os.getenv("PRODUCTION") == "true"
    password = password or ""
    attempts = deque()
    lock = Lock()

    def token(value):
        return Fernet(secret).encrypt(value.encode()).decode()

    def valid(data, expected, ttl):
        if not data or not secret:
            return False
        try:
            return hmac.compare_digest(
                Fernet(secret).decrypt(data.encode(), ttl=ttl), expected.encode()
            )
        except (InvalidToken, ValueError):
            return False

    identity = "staff:" + hashlib.sha256(password.encode()).hexdigest()

    def staff(request):
        if not require_login:
            return True
        return bool(password and valid(request.cookies.get("ndr_session"), identity, 8 * 3600))

    @app.middleware("http")
    async def protect(req: Request, call_next):
        path = req.url.path
        req.state.staff = staff(req)
        req.state.auth_required = require_login
        if (
            req.method in ("POST", "PUT")
            and req.headers.get("content-type", "").split(";")[0].strip() != "application/json"
        ):
            return Response('{"detail":"Expected JSON."}', 415, media_type="application/json")
        if path.startswith(("/api/chat", "/api/ops")):
            parts = path.strip("/").split("/")
            customer_path = len(parts) >= 3 and parts[1] == "chat"
            if customer_path:
                if require_login and req.state.staff:
                    return Response(
                        '{"detail":"Open the customer link in a separate private browser session."}',
                        403, media_type="application/json",
                    )
                if not valid(req.headers.get("x-chat-ticket"), "chat:" + parts[2], 7 * 86400):
                    return Response('{"detail":"Invalid or expired customer link."}', 401,
                                    media_type="application/json")
            elif not req.state.staff:
                return Response('{"detail":"Please sign in."}', 401, media_type="application/json")
        response = await call_next(req)
        response.headers["Cache-Control"] = "no-store"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["X-Frame-Options"] = "DENY"
        return response

    @app.post("/api/login")
    def login(data: Login, response: Response):
        with lock:
            now = time.monotonic()
            while attempts and attempts[0] < now - 60:
                attempts.popleft()
            if len(attempts) >= 10:
                raise HTTPException(429, "Wait one minute before trying again.")
            if not secret or len(password) < 12:
                raise HTTPException(
                    503,
                    "Run setup and configure a staff password of at least 12 characters.",
                )
            if not secrets.compare_digest(
                data.password.get_secret_value().encode(), password.encode()
            ):
                attempts.append(now)
                raise HTTPException(401, "Incorrect password.")
        response.set_cookie(
            "ndr_session",
            token(identity),
            secure=production,
            httponly=True,
            samesite="strict",
            max_age=28800,
        )
        return {"ok": True}

    @app.post("/api/logout")
    def logout(response: Response):
        response.delete_cookie("ndr_session")
        return {"ok": True}

    def invite(db, chat):
        # The caller holds the conversation row lock. Concurrent opens reuse one ticket.
        subject = "chat:" + str(chat)
        box = Fernet(secret)
        row = db.execute("SELECT encrypted_ticket FROM customer_invitations WHERE conversation_id=%s",
                         (chat,)).fetchone()
        if row:
            stored = box.decrypt(bytes(row[0])).decode()
            if valid(stored, subject, 7 * 86400):
                return stored
        issued = token(subject)
        db.execute("""INSERT INTO customer_invitations (conversation_id, encrypted_ticket)
                      VALUES (%s,%s) ON CONFLICT (conversation_id) DO UPDATE
                      SET encrypted_ticket=excluded.encrypted_ticket""",
                   (chat, box.encrypt(issued.encode())))
        return issued

    return invite
