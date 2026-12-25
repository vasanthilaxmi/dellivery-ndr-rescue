"""Additional end-to-end regressions, including negative controls. No live API calls."""
import os
import unittest
from datetime import datetime, timezone
from unittest.mock import Mock, patch

import httpx

from backend import delivery_ai, dialogue, recovery, slots
from backend.ops import cost_per_rescue
from tests import test_pilot


class SubmissionChecks(unittest.TestCase):
    def setUp(self):
        env = patch.dict(os.environ, {"DELIVERY_AI": "false", "PILOT_COST_INR": ""})
        env.start()
        self.addCleanup(env.stop)
        test_pilot.Pilot.setUp(self)

    tearDown = test_pilot.Pilot.tearDown
    start = test_pilot.Pilot.start
    send = test_pilot.Pilot.send
    data = test_pilot.Pilot.data

    def test_opt_out_during_proposal(self):
        for msg in ["Please stop messaging me!", "stop calling me", "band karo", "please stop texting me"]:
            self.start()
            self.send("tomorrow morning")
            with patch.object(delivery_ai, "enabled", return_value=True), patch.object(delivery_ai, "interpret") as llm:
                self.assertEqual(self.send(msg), [])
                self.assertEqual(self.send("yes"), [])
                llm.assert_not_called()
            self.assertTrue(self.data()["stopped"])
            self.assertEqual(self.q(
                "SELECT kind FROM actions WHERE conversation_id=%s AND status='succeeded'", (self.id,)
            ).fetchall(), [("opt_out",)])
        for msg in ["near the bus stop", "please stop delivery", "don't stop messaging me",
                    "return band karo", "call me tomorrow", "do not cancel"]:
            self.assertFalse(dialogue.stop(msg), msg)

    def test_language_preference_with_pending_action(self):
        for msg in ["i want in english", "english please", "I need it in English"]:
            self.start(language="hi")
            self.send("कल शाम")
            proposal = self.data()["proposal_id"]
            reply = self.send(msg)[0]["text"]
            self.assertIn("English", reply)
            self.assertEqual(self.data()["proposal_id"], proposal)
            self.assertEqual(self.data()["reply_language"], "en")
            self.assertIn("rescheduled", self.send("हाँ")[0]["text"])
        self.assertIsNone(slots.requested_language("I want it in English Street, near the park"))

    def test_scheduling(self):
        for text in ["This is useless, deliver tomorrow evening", "kal sham", "tomorrow 6pm",
                     "tomorrow at 18:30", "not today, tomorrow evening", "tomorrow 5:45 pm"]:
            self.start()
            self.send(text)
            self.assertEqual(self.data()["state"], "awaiting_confirmation", text)
            self.assertIsNone(self.data()["booking"])
            self.send("ஆமா")
            self.assertEqual(self.data()["booking"], {"day": "2026-12-24", "slot": "evening"})
        for text in ["not today", "tomorrow 1am", "tomorrow 7am or 6pm",
                     "tomorrow 6pm morning", "tomorrow before 7pm", "don't deliver tomorrow evening"]:
            self.start()
            self.send(text)
            self.assertIsNone(self.data()["proposal_id"], text)
        self.start()
        self.send("tomorrow")
        self.send("6pm")
        self.assertEqual(self.data()["state"], "awaiting_confirmation")

    def test_explicit_request_survives_model_outage(self):
        with patch.dict(os.environ, {"DELIVERY_AI": "true", "GROQ_API_KEY": "fake"}), patch.object(
            delivery_ai, "select", side_effect=ValueError("unavailable")
        ), patch.object(delivery_ai, "pause"):
            for msg in ["This is useless, deliver tomorrow evening", "kal sham", "not today, tomorrow evening"]:
                self.start()
                self.send(msg)
                self.assertEqual(self.data()["state"], "awaiting_confirmation")

    def policy(self, actions):
        self.q("""INSERT INTO brand_config(tenant_id,brand,tone,languages,allowed_actions)
            SELECT tenant_id,'Demo','friendly',ARRAY['en'],%s FROM conversations WHERE id=%s
            ON CONFLICT (tenant_id,brand) DO UPDATE SET allowed_actions=excluded.allowed_actions""",
            (actions, self.id))

    def test_brand_settings_do_not_bypass_stop(self):
        self.start()
        self.policy(["reattempt"])
        self.start(language="ta")
        case = self.data()
        self.assertEqual(case["language"], "en")
        self.assertTrue(any(e["description"].startswith("Hi!") for e in case["timeline"]))
        self.send("cancel order")
        self.assertEqual(self.data()["handled_by"], "human")
        self.send("stop calling me")
        self.assertTrue(self.data()["stopped"])
        self.start()
        self.send("tomorrow morning")
        self.policy([])
        self.send("yes")
        self.assertIsNone(self.data()["booking"])
        self.start()
        self.send("yes, tomorrow morning")
        self.assertIsNone(self.data()["booking"])
        self.assertEqual(self.data()["handled_by"], "human")
        self.start()
        self.send("Tamil please")
        self.assertEqual(self.data()["handled_by"], "human")

    def test_cost_and_verified_delivery(self):
        self.start()
        self.send("Tomorrow morning")
        self.send("Yes")
        tenant, awb = self.q("SELECT tenant_id,awb FROM conversations WHERE id=%s", (self.id,)).fetchone()
        client = Mock()
        def poll(status, items):
            client.get.return_value = httpx.Response(
                200, request=httpx.Request("GET", "https://example.invalid"),
                json={"awb": awb, "status": status, "timeline": items})
            return recovery.poll_delivery(self.db, client, tenant, awb)
        at = datetime.now(timezone.utc).isoformat()
        event = {"event": "DELIVERED", "at": at}
        with patch.dict(os.environ, {"PILOT_COST_INR": "42.50"}):
            def metrics():
                return self.client.get("/api/ops").json()["metrics"]
            self.assertIsNone(metrics()["cost_per_rescue_inr"])
            self.assertFalse(poll("REATTEMPT_SCHEDULED", [event]))
            self.assertFalse(poll("DELIVERED", [None, {}, {"event":"DELIVERED","at":"2000-01-01T00:00:00Z"}]))
            self.assertTrue(poll("DELIVERED", [event]))
            self.assertFalse(poll("DELIVERED", [event]))
            self.assertEqual(metrics()["rescued"],1)
            self.assertEqual(metrics()["rate"],100)
            self.assertEqual(metrics()["cost_per_rescue_inr"],42.50)
            self.assertEqual(cost_per_rescue(2),21.25)
        self.assertIsNone(cost_per_rescue(1))

    def test_clock_with_calendar_dates(self):
        from datetime import date
        for text, day in [("day after tomorrow 6pm",25),("2026-12-24 6:30pm",24)]:
            self.assertEqual(slots.parse_slot(text, date(2026,12,23)), (date(2026,12,day), "evening"))

    def test_startup_poll_and_health(self):
        import threading
        from contextlib import contextmanager
        import psycopg
        from backend import jobs
        from fastapi import FastAPI
        from fastapi.testclient import TestClient

        ready = threading.Event()

        @contextmanager
        def database():
            with psycopg.connect(self.dsn, autocommit=True) as db:
                yield db

        def poll(db):
            db.execute("SELECT 1")
            ready.set()

        self.assertTrue(self.client.get("/health").json()["ok"])
        lifespan = jobs.scheduler(database, None, self.secret, poll, True)
        with TestClient(FastAPI(lifespan=lifespan)):
            self.assertTrue(ready.wait(3), "First poll did not run at startup")

    def test_restricted_brand_greetings(self):
        self.start()
        self.policy(["reattempt"])
        self.start(reason="ADDRESS_ISSUE")
        case = self.data()
        self.assertEqual(case["handled_by"], "human")
        self.assertFalse(any("house number" in e["description"] for e in case["timeline"]))
        self.start(reason="COD_NOT_READY")
        self.assertTrue(any("day and slot" in e["description"] for e in self.data()["timeline"]))
        self.policy(["prepaid"])
        self.start(reason="COD_NOT_READY")
        self.assertTrue(any("online payment" in e["description"] and "another delivery time" not in e["description"]
                            for e in self.data()["timeline"]))
        self.start(reason="CUSTOMER_REFUSED")
        self.assertEqual(self.data()["handled_by"], "human")
