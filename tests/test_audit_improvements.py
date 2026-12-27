"""Tests for Retry-After parsing, llm_usage tracking, Brand Config API, ops metrics, and no_promise phrasing."""
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
import json
import os
import unittest
from unittest.mock import patch

import httpx

from backend import delivery_ai, dialogue, tms
from tests import test_pilot


class AuditImprovements(unittest.TestCase):
    setUp = test_pilot.Pilot.setUp
    tearDown = test_pilot.Pilot.tearDown
    start = test_pilot.Pilot.start
    send = test_pilot.Pilot.send
    data = test_pilot.Pilot.data

    def test_retry_after_formats(self):
        self.assertEqual(tms._retry_after_seconds(None), 1.0)
        self.assertEqual(tms._retry_after_seconds("5"), 5.0)
        self.assertAlmostEqual(tms._retry_after_seconds("2.5"), 2.5)
        self.assertEqual(tms._retry_after_seconds("0"), 1.0)
        self.assertIsNone(tms._retry_after_seconds("61"))
        self.assertIsNone(tms._retry_after_seconds("invalid"))
        future = format_datetime(datetime.now(timezone.utc) + timedelta(seconds=4), usegmt=True)
        parsed = tms._retry_after_seconds(future)
        self.assertIsNotNone(parsed)
        self.assertTrue(1.0 <= parsed <= 6.0)

    def test_no_promise_discount_bargaining(self):
        for text in (
            "50 rupaye kam karo tabhi lunga",
            "Can you lower the price a bit?",
            "Please waive the charge or give price cut",
            "Bill kam kardo bhai",
        ):
            self.assertEqual(dialogue.intent(text), "no_promise", text)
        self.assertIsNone(dialogue.intent("tomorrow evening"))

    def test_brand_config_api_and_ops_metrics(self):
        # Staff auth required
        self.assertEqual(self.customer.get("/api/ops/brands").status_code, 401)
        self.start()

        listing = self.client.get("/api/ops/brands")
        self.assertEqual(listing.status_code, 200)
        self.assertIn("Demo", listing.json()["discovered"])

        saved = self.client.put(
            "/api/ops/brands/Demo",
            json={"tone": "friendly", "languages": ["en", "hinglish"], "allowed_actions": ["reattempt", "prepaid"]},
        )
        self.assertEqual(saved.status_code, 200, saved.text)
        self.assertEqual(saved.json()["tone"], "friendly")

        # Invalid payload rejected
        bad = self.client.put(
            "/api/ops/brands/Demo",
            json={"tone": "rude", "languages": [], "allowed_actions": ["reattempt"]},
        )
        self.assertEqual(bad.status_code, 422)

        # Non-JSON PUT rejected
        bad_ct = self.client.put("/api/ops/brands/Demo", content="tone=friendly", headers={"Content-Type": "text/plain"})
        self.assertEqual(bad_ct.status_code, 415)

        # Verify llm_usage recorded cleanly and surfaced in /api/ops metrics
        row = self.q("SELECT tenant_id, ndr_id, awb, id FROM conversations WHERE id=%s", (self.id,)).fetchone()
        case = {"tenant_id": row[0], "ndr_id": row[1], "awb": row[2], "id": row[3]}
        with patch.dict(os.environ, {"GROQ_INPUT_INR_PER_1M": "10", "GROQ_OUTPUT_INR_PER_1M": "20"}):
            delivery_ai._record_usage(
                self.db,
                case,
                {"model": "test-model", "usage": {"prompt_tokens": 1000, "completion_tokens": 500}},
            )
        ops = self.client.get("/api/ops")
        self.assertEqual(ops.status_code, 200)
        m = ops.json()["metrics"]
        self.assertEqual(m["ai_calls"], 1)
        self.assertEqual(m["ai_tokens"], 1500)
        self.assertAlmostEqual(m["ai_cost_inr"], 0.02, places=4)
        self.assertIn("reattempt", m)
        self.assertIn("action_rate", m)
        self.assertIn("chat_minutes", m)
        # Backdated NDR (10 days ago) keeps headline SLA large while chat_minutes stays small
        self.q("UPDATE ndr_events SET attempted_at=now()-interval '10 days' WHERE awb=(SELECT awb FROM conversations WHERE id=%s)", (self.id,))
        self.send("tomorrow morning")
        self.send("yes")
        m2 = self.client.get("/api/ops").json()["metrics"]
        self.assertGreater(float(m2["minutes"]), 14000)
        self.assertLess(float(m2["chat_minutes"]), 5)

    def test_get_retries_with_jitter(self):
        attempts = []

        def handler(req):
            attempts.append(req.method)
            if len(attempts) < 4:
                return httpx.Response(500, json={"error": "flaky"})
            return httpx.Response(200, json={"ok": True})

        with tms.TransportClient("k", "eval-x", httpx.MockTransport(handler)) as c:
            with patch("backend.tms.sleep"):
                res = c.get("/v1/ndr")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(len(attempts), 4)

    def test_refused_conversation_followups(self):
        # "i want it" with no proposal asks for a day and slot instead of "What should I correct?"
        self.start("CUSTOMER_REFUSED")
        reply = self.send("i want it")[0]["text"]
        self.assertIn("day and slot", reply.lower())
        self.assertNotIn("correct", reply.lower())

        # Groq reschedule without day/slot asks for day/slot instead of repeating refusal opener
        answer = delivery_ai.Interpretation(
            intent="reschedule", language="en", day="unknown", window="unknown",
            question="Which day and slot work for your delivery?",
        )
        with patch.dict(os.environ, {"DELIVERY_AI": "true", "GROQ_API_KEY": "synthetic"}), patch.object(
            delivery_ai, "reserve", return_value=True
        ), patch.object(delivery_ai, "select", return_value=(answer, None)):
            reply = self.send("reschedule it")[0]["text"]
            self.assertIn("day and slot", reply.lower())
            self.assertNotIn("refusal", reply.lower())

        # Groq clarify fallback question on CUSTOMER_REFUSED is preserved instead of overwritten
        clarify = delivery_ai.Interpretation(
            intent="clarify", language="en", day="unknown", window="unknown",
            question="Would you like a new delivery slot or a return?",
        )
        with patch.dict(os.environ, {"DELIVERY_AI": "true", "GROQ_API_KEY": "synthetic"}), patch.object(
            delivery_ai, "reserve", return_value=True
        ), patch.object(delivery_ai, "select", return_value=(clarify, None)):
            reply = self.send("i want the order")[0]["text"]
            self.assertEqual(reply, "Would you like a new delivery slot or a return?")

        # Ambiguous "slot or a return?" keeps asking for clarification on bare "yes"
        reply = self.send("yes")[0]["text"]
        self.assertIn("refusal", reply.lower())

        # Bare "yes" right after a scheduling question asks for day and slot, not refusal opener
        sched_q = delivery_ai.Interpretation(
            intent="clarify", language="en", day="unknown", window="unknown",
            question="Would you like to schedule a new delivery time for your parcel?",
        )
        with patch.dict(os.environ, {"DELIVERY_AI": "true", "GROQ_API_KEY": "synthetic"}), patch.object(
            delivery_ai, "reserve", return_value=True
        ), patch.object(delivery_ai, "select", return_value=(sched_q, None)):
            self.send("can we fix this")
        reply = self.send("yes")[0]["text"]
        self.assertIn("day and slot", reply.lower())
        self.assertNotIn("refusal", reply.lower())

        # Once booked (resolved), unclear reply never repeats the initial refusal opener
        self.send("tomorrow morning")
        self.send("yes")
        self.assertEqual(self.data()["state"], "resolved")
        reply = self.send("could u change it npw")[0]["text"]
        self.assertNotIn("refusal", reply.lower())

    def test_auto_resume_and_resume_endpoint(self):
        from backend import jobs

        # 1. Unattended no_response timeout auto-resumes bot on late customer reply
        self.start()
        self.q("UPDATE reminders SET due_at=now()-interval '2 hours' WHERE conversation_id=%s", (self.id,))
        jobs.timers(self.db)
        self.q("UPDATE reminders SET sent_at=now()-interval '2 hours', handoff_due_at=now()-interval '1 minute' WHERE conversation_id=%s", (self.id,))
        jobs.timers(self.db)
        self.assertEqual(self.data()["handled_by"], "human")
        replies = self.send("tomorrow evening")
        self.assertTrue(replies)
        self.assertIn("2026-12-24", replies[0]["text"])
        self.assertEqual(self.data()["handled_by"], "bot")
        events = [e[0] for e in self.q("SELECT event_type FROM timeline_events WHERE conversation_id=%s ORDER BY id", (self.id,))]
        self.assertIn("returned_to_bot", events)

        # 2. Manual staff takeover NEVER auto-resumes on customer reply
        self.assertEqual(self.client.post(self.ops + "/takeover", json={}).status_code, 200)
        self.assertEqual(self.data()["handled_by"], "human")
        self.assertEqual(self.send("tomorrow morning"), [])
        self.assertEqual(self.data()["handled_by"], "human")

        # 3. Manual "Return to bot" endpoint hands chat back to bot
        self.assertEqual(self.customer.post(self.ops + "/resume", json={}).status_code, 401)
        self.assertEqual(self.client.post(self.ops + "/resume", json={}).status_code, 200)
        self.assertEqual(self.data()["handled_by"], "bot")
        self.assertTrue(self.send("tomorrow morning"))

        # 4. no_response followed by a staff message NEVER auto-resumes
        self.start()
        self.q("UPDATE reminders SET due_at=now()-interval '2 hours' WHERE conversation_id=%s", (self.id,))
        jobs.timers(self.db)
        self.q("UPDATE reminders SET sent_at=now()-interval '2 hours', handoff_due_at=now()-interval '1 minute' WHERE conversation_id=%s", (self.id,))
        jobs.timers(self.db)
        self.assertEqual(self.client.post(self.ops + "/reply", json={"text": "Hello from ops team"}).status_code, 200)
        self.assertEqual(self.send("tomorrow evening"), [])
        self.assertEqual(self.data()["handled_by"], "human")

        # 5. sandbox-ndr requires staff auth and live sandbox mode
        self.assertEqual(self.customer.post("/api/ops/sandbox-ndr", json={}).status_code, 401)
        self.assertEqual(self.client.post("/api/ops/sandbox-ndr", json={}).status_code, 409)

    def test_chat_transcript_bug_fixes(self):
        from backend import address, followup

        # 1. Embedded "<place> near <landmark>" splits cleanly without touching comma addresses
        parsed = address.collect_reply("Ramnagar near temple", {})
        self.assertEqual(parsed.get("_place"), "Ramnagar")
        self.assertEqual(parsed.get("landmark"), "temple")
        full = address.collect_reply("12 MG Road, near metro, Pune, 400013", {})
        self.assertEqual(full.get("pincode"), "400013")
        self.assertEqual(full.get("city"), "Pune")
        self.assertEqual(full.get("landmark"), "metro")

        # 2. Rejected pincode is not stuck in address_draft on the next turn
        self.start(reason="ADDRESS_ISSUE")
        first = self.send("000000")[0]["text"].lower()
        self.assertIn("pincode", first)
        follow = self.send("Ramnagar")[0]["text"].lower()
        self.assertNotIn("couldn’t verify service", follow)
        self.assertIn("pincode", follow)

        # 3. General ETA/status questions route to read-only status without LLM
        self.assertTrue(followup.status_question("when will order come"))
        self.assertFalse(followup.return_question("when will order come"))
        self.assertTrue(followup.return_question("is my order cancelled?"))
        with patch.dict(os.environ, {"DELIVERY_AI": "false"}):
            eta = self.send("when will order come")[0]["text"]
            self.assertIn("No live location", eta)
            cancel_q = self.send("is my order cancelled?")[0]["text"]
            self.assertIn("no confirmed return", cancel_q.lower())

        # 4. 3-letter slot shorthand ("evg") resolves after a held day prompt
        self.start(reason="CUSTOMER_NOT_REACHABLE")
        ask = self.send("kal")[0]["text"]
        self.assertIn("2026-12-24", ask)
        prop = self.send("evg")[0]["text"].lower()
        self.assertIn("2026-12-24", prop)
        self.assertTrue("shaam" in prop or "evening" in prop, prop)

        # 5. "switch to cod" after prepaid returns clear prepaid_locked message
        self.start(reason="COD_NOT_READY")
        self.send("pay online")
        self.send("yes")
        self.assertEqual(self.data()["outcome"], "prepaid")
        cod_reply = self.send("switch to cod")[0]["text"].lower()
        self.assertIn("already been requested", cod_reply)
        self.assertIn("delivery team", cod_reply)

        # 6. Polite gratitude after resolution returns welcome reply, not "already confirmed"
        thx = self.send("thank you")[0]["text"].lower()
        self.assertIn("welcome", thx)
        self.assertNotIn("already confirmed", thx)

    def test_staff_login_disabled_keeps_customer_tickets(self):
        from fastapi.testclient import TestClient
        from backend.main import create_app

        app = create_app(
            dsn=self.dsn,
            secret=self.secret,
            enable_eval=False,
            password="",
            require_login=False,
        )
        with TestClient(app) as client:
            cfg = client.get("/api/config")
            self.assertEqual(cfg.status_code, 200)
            self.assertEqual(cfg.json()["auth_required"], False)
            self.assertEqual(cfg.json()["staff"], True)

            # Staff endpoints are directly accessible without a login cookie
            self.assertEqual(client.get("/api/ops").status_code, 200)

            # Customer chat endpoints still require a valid X-Chat-Ticket
            opened = client.post("/api/chat", json={"reason": "CUSTOMER_NOT_REACHABLE", "language": "en"})
            self.assertEqual(opened.status_code, 200)
            chat_id = opened.json()["conversation_id"]
            ticket = client.post(f"/api/ops/{chat_id}/invite", json={}).raise_for_status().json()["ticket"]
            self.assertEqual(client.get(f"/api/chat/{chat_id}").status_code, 401)
            ok = client.get(f"/api/chat/{chat_id}", headers={"X-Chat-Ticket": ticket})
            self.assertEqual(ok.status_code, 200)

