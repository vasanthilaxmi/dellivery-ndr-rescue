import os
import unittest
import uuid
from datetime import date
from pathlib import Path
from unittest.mock import patch

import httpx
import psycopg
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient

from backend import jobs, slots
from backend.main import create_app
from backend.tms import DemoTMS


class Pilot(unittest.TestCase):
    def setUp(self):
        dsn = os.environ["TEST_DATABASE_URL"]
        self.db = psycopg.connect(dsn, autocommit=True)
        self.q = self.db.execute
        self.schema = "pilot_" + uuid.uuid4().hex
        self.q("CREATE SCHEMA " + self.schema)
        self.q("SET search_path TO " + self.schema)
        self.q(Path("db/schema.sql").read_text(encoding="utf-8"))
        self.dsn = psycopg.conninfo.make_conninfo(dsn, options="-c search_path=" + self.schema)
        self.secret = Fernet.generate_key().decode()
        clock = patch("backend.slots.today", return_value=date(2026, 12, 23))
        clock.start()
        self.addCleanup(clock.stop)
        self.app = create_app(
            self.dsn, self.secret, True, web_key="", password="staff-password-123"
        )
        self.client = TestClient(self.app)
        self.customer = TestClient(self.app)
        self.addCleanup(self.customer.close)
        self.addCleanup(self.client.close)
        self.assertEqual(self.client.get("/api/ops").status_code, 401)
        self.client.post(
            "/api/login", json={"password": "staff-password-123"}
        ).raise_for_status()

    def tearDown(self):
        self.q("ROLLBACK")
        self.q("DROP SCHEMA " + self.schema + " CASCADE")
        self.db.close()

    def start(self, reason="CUSTOMER_NOT_REACHABLE", language="en"):
        r = (
            self.client.post("/api/chat", json=dict(reason=reason, language=language))
            .raise_for_status()
            .json()
        )
        self.id = r["conversation_id"]
        self.url = "/api/chat/" + self.id
        self.ops = "/api/ops/" + self.id
        self.customer.headers["X-Chat-Ticket"] = self.client.post(
            self.ops + "/invite", json={}
        ).raise_for_status().json()["ticket"]
        self.assertTrue(r["messages"])

    def send(self, text):
        return (
            self.customer.post(self.url + "/messages", json={"text": text})
            .raise_for_status()
            .json()["messages"]
        )

    def data(self):
        return self.customer.get(self.url).raise_for_status().json()

    def test_yes_dates_and_persistent_language(self):
        for text, answer, day in [
            ("Friday evening", "ok", 25),
            ("24 Dec morning", "theek hai", 24),
            ("nahi, parso shaam", "sari", 25),
        ]:
            self.start()
            self.send("tomorrow afternoon")
            self.send(text)
            self.assertEqual(self.data()["state"], "awaiting_confirmation")
            self.send(answer)
            self.assertEqual(self.data()["booking"]["day"], "2026-12-" + str(day))
        self.start(language="hi")
        self.send("2026-12-24 evening")
        self.send("Yes")
        self.assertEqual(self.data()["language"], "hi")
        for t in [
            "not tomorrow evening",
            "nahi parso shaam",
            "Sunday morning or Friday evening",
            "31 Feb morning",
        ]:
            self.assertIsNone(slots.parse_slot(t, date(2026, 12, 23)))

    def test_worker_recovers_and_escalates(self):
        self.start()
        self.send("tomorrow afternoon")
        original = DemoTMS.respond

        def offline(mock, request):
            return httpx.Response(503)

        with patch.object(DemoTMS, "respond", offline), patch("backend.tms.sleep"):
            self.send("ok")
            self.assertEqual(self.data()["state"], "processing")
        self.q("UPDATE actions SET next_retry_at=now()")
        self.app.state.tick(self.db)
        self.app.state.tick(self.db)
        self.assertEqual(self.data()["state"], "resolved")
        self.assertEqual(
            self.q("SELECT count(*) FROM actions WHERE status='succeeded'").fetchone()[0],
            1,
        )
        self.start()
        self.send("Friday morning")
        with patch.object(DemoTMS, "respond", offline), patch("backend.tms.sleep"):
            self.send("yes")
            self.q(
                "UPDATE actions SET next_retry_at=now(),retry_count=4 WHERE status='uncertain'"
            )
            self.app.state.tick(self.db)
        self.assertEqual(self.data()["handled_by"], "human")
        self.assertEqual(self.data()["state"], "open")
        self.assertIs(DemoTMS.respond, original)

    def test_address_pin_replacement_mask(self):
        self.start("ADDRESS_ISSUE")
        self.send("Flat 8, Park Road, near school, pincode 000000")
        self.assertFalse(self.data()["proposal_id"])
        self.send("400013")
        self.send("ok")
        self.assertEqual(self.data()["outcome"], "address")
        self.send("Flat 9, Park Road, near school, pincode 400013")
        self.send("sari")
        self.assertEqual(
            self.q("SELECT count(*) FROM actions WHERE status='succeeded'").fetchone()[0],
            2,
        )
        self.assertNotIn("Park Road", self.client.get(self.ops).text)

    def test_timer_and_takeover(self):
        self.start()
        self.q("UPDATE reminders SET due_at=now()")
        jobs.timers(self.db)
        jobs.timers(self.db)
        self.assertEqual(
            self.q("SELECT count(*) FROM messages WHERE is_reminder").fetchone()[0], 1
        )
        self.q(
            "UPDATE reminders SET sent_at=now()-interval '2 minutes',handoff_due_at=now()-interval '1 minute'"
        )
        jobs.timers(self.db)
        self.assertEqual(self.data()["handled_by"], "human")
        self.send("STOP")
        self.assertTrue(self.data()["stopped"])
        self.assertEqual(
            self.client.post(self.ops + "/reply", json={"text": "Hi"}).status_code, 409
        )

    def test_access_invite_staff(self):
        self.start()
        ticket = self.client.post(self.ops + "/invite", json={}).json()["ticket"]
        guest = TestClient(self.app)
        self.assertEqual(guest.get(self.url).status_code, 401)
        guest.headers["x-chat-ticket"] = ticket
        self.assertEqual(guest.get(self.url).status_code, 200)
        self.assertEqual(guest.get("/api/ops").status_code, 401)
        self.client.post(self.ops + "/takeover", json={}).raise_for_status()
        self.assertEqual(self.send("Friday evening"), [])
        self.client.post(
            self.ops + "/reply", json={"text": "Please confirm receipt."}
        ).raise_for_status()
        self.assertIn("confirm receipt", guest.get(self.url).text)
        self.start()
        self.assertEqual(guest.get(self.url).status_code, 401)
        guest.close()

    def test_handoff_and_stop(self):
        self.start()
        self.assertTrue(self.send("operator"))
        self.assertEqual(self.data()["handled_by"], "human")
        self.send("STOP")
        self.assertTrue(self.data()["stopped"])

    def test_paginated_poll_deduplicates_and_replies_on_unknown_reason(self):
        seen = []

        def route(req):
            if req.url.path == "/v1/ndr":
                page = int(req.url.params["page"])
                seen.append(page)
                return httpx.Response(
                    200,
                    json={
                        "next_page": page + 1 if page < 2 else None,
                        "data": [
                            dict(
                                awb="A" + str(page),
                                ndr_id="N" + str(page),
                                attempted_at="2026-12-22T06:00:00Z",
                                reason_code="ADDRESS_ISSUE" if page == 1 else "NEW_REASON",
                                customer=dict(
                                    preferred_language="ta",
                                    phone=str(9000000000 + page),
                                ),
                            )
                        ],
                    },
                )
            return httpx.Response(
                200, json={"awb": req.url.path.split("/")[-1], "status": "NDR"}
            )

        app = create_app(
            self.dsn, self.secret, True, httpx.MockTransport(route), web_key="test-api"
        )
        app.state.poll(self.db)
        app.state.poll(self.db)
        self.assertEqual(seen, [1, 2, 1, 2])
        self.assertEqual(self.q("SELECT count(*) FROM conversations").fetchone()[0], 2)
        self.assertEqual(self.q("SELECT count(*) FROM messages").fetchone()[0], 2)
        self.assertEqual(
            self.q("SELECT count(*) FROM conversations WHERE handled_by='human'").fetchone()[0],
            1,
        )

    def test_denials_and_phrases_never_write(self):
        self.start()
        self.send("Friday evening")
        self.send("no")
        self.send("ok")
        self.send("don't return this")
        self.send("ok")
        self.send("refund please")
        self.send("ok")
        self.assertEqual(
            self.q("SELECT count(*) FROM actions WHERE confirmed_at IS NOT NULL").fetchone()[0],
            0,
        )
        self.assertFalse(self.data()["proposal_id"])

    def test_reply_cancels_timer_and_resolved_stop_is_final(self):
        self.start()
        self.send("Friday morning")
        self.q("UPDATE reminders SET due_at=now()")
        jobs.timers(self.db)
        self.assertEqual(
            self.q("SELECT count(*) FROM messages WHERE is_reminder").fetchone()[0], 0
        )
        self.send("ok")
        self.assertEqual(self.send("STOP"), [])
        self.assertEqual(self.send("ok"), [])
        self.assertTrue(self.data()["stopped"])

    def test_new_action_types_after_dropped_write(self):
        for reason, text, outcome in [
            (
                "ADDRESS_ISSUE",
                "Flat 7, Lake Road, near Test Park, Mumbai, 400013",
                "address",
            ),
            ("COD_NOT_READY", "Please send a UPI link", "prepaid"),
            ("CUSTOMER_REFUSED", "Return it", "rto"),
        ]:
            r = (
                self.client.post("/api/chat", json={"reason": reason, "lose_reply": True})
                .raise_for_status()
                .json()
            )
            self.id = r["conversation_id"]
            self.url = "/api/chat/" + self.id
            self.customer.headers["X-Chat-Ticket"] = self.client.post(
                "/api/ops/" + self.id + "/invite", json={}
            ).raise_for_status().json()["ticket"]
            self.send(text)
            self.assertEqual(self.data()["state"], "awaiting_confirmation")
            self.send("ok")
            self.send("yes")
            history = self.data()
            self.assertEqual(history["outcome"], outcome)
            self.assertEqual(
                sum(e["description"] == outcome + "_verified" for e in history["timeline"]),
                1,
            )
            self.assertEqual(
                self.q(
                    "SELECT count(*) FROM actions WHERE conversation_id=%s", (self.id,)
                ).fetchone()[0],
                1,
            )
