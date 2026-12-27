"""Conversation-level regressions for dates, private drafts and verified actions."""
from datetime import date
import json
import os
import unittest
from unittest.mock import patch

from backend import delivery_ai, slots
from tests import test_intent_privacy, test_pilot


class DeliveryContext(unittest.TestCase):
    # The fixture intercepts the HTTP transport. No provider or tenant secrets.
    setUp = test_intent_privacy.ModelRouteTests.setUp
    tearDown = test_pilot.Pilot.tearDown
    start = test_pilot.Pilot.start
    send = test_pilot.Pilot.send
    data = test_pilot.Pilot.data

    def writes(self):
        return self.q("""SELECT kind, payload FROM actions
                         WHERE conversation_id=%s AND status='succeeded'
                         ORDER BY completed_at""", (self.id,)).fetchall()

    def test_coverage_without_model_is_read_only(self):
        self.start("ADDRESS_ISSUE")
        # An address case can start with the shipment city already saved.
        sql = "SELECT address_draft FROM conversations WHERE id=%s"
        original = self.q(sql, (self.id,)).fetchone()[0]
        with patch.dict(os.environ, DELIVERY_AI="false"):
            for question, expected in [
                ("Do you deliver to 400013?", "serves this PIN"),
                ("Is 999999 serviceable?", "does not serve"),
                ("Is delivery available at 400013?", "serves this PIN"),
            ]:
                self.assertIn(expected, self.send(question)[0]["text"])
                self.assertIsNone(self.data()["proposal_id"])
                self.assertEqual(self.q(sql, (self.id,)).fetchone()[0], original)
            self.send("Flat 12, Lake Road, near Test Park, Mumbai, 400013")
            self.assertEqual(self.data()["proposed_action"], "address")
            self.assertFalse(self.writes())

    def test_coverage_preserves_booking_and_respects_stop(self):
        self.start()
        self.send("tomorrow morning")
        proposal = self.data()["proposal_id"]
        self.assertIsNotNone(proposal)
        self.assertIn("serves this PIN", self.send("Do you serve PIN 400013?")[0]["text"])
        self.assertEqual(self.data()["proposal_id"], proposal)
        self.assertFalse(self.writes())
        self.assertFalse(self.requests)
        self.send("STOP")
        self.assertFalse(self.send("Is 400013 serviceable?"))

    def test_numeric_revisions_and_sunday(self):
        with patch.object(slots, "today", return_value=date(2026,12,26)):
            self.start()
            for text in ("tmr eveninh", "tomorrow evening"):
                self.assertIn("Sunday", self.send(text)[0]["text"])
                self.assertIsNone(self.data()["proposal_id"])
            for text, day, slot in (("29th",29,"evening"), ("28",28,"evening"),
                                    ("2026-12-28 afternoon",28,"afternoon"), ("29-12-2026",29,"afternoon")):
                reply = self.send(text)[0]["text"]
                self.assertIn(f"2026-12-{day}", reply)
                self.assertIn(slot, reply)
                self.assertFalse(self.writes())
            self.send("tomorrow evening")
            self.send("monday evening")
            self.send("Yes")
            self.assertEqual(self.data()["booking"], {"day":"2026-12-28", "slot":"evening"})
            self.assertEqual(len(self.writes()), 1)
            self.assertFalse(self.requests)

    def test_dates_outside_context_or_invalid(self):
        self.start()
        self.send("25")
        self.assertIsNone(self.data()["proposal_id"])
        self.send("tomorrow evening")
        self.send("31-02-2027")
        self.send("yes")
        self.assertFalse(self.writes())
        self.assertIsNone(self.data()["booking"])
        today = date(2026,12,31)
        self.assertEqual(slots.short_day("1st", today), date(2027,1,1))
        self.assertEqual(slots.parse_slot("02/01/2027 afternoon", today), (date(2027,1,2), "afternoon"))
        for text in ("4-34/1", "507128", "2th", "00", "32", "55555", "1234567890"):
            self.assertIsNone(slots.short_day(text, today))

    def test_model_routing_on_available_day_and_fallback(self):
        self.start()
        self.result.update(window="evening")
        with patch.dict(os.environ, DELIVERY_AI_TRACE="true"), self.assertLogs("uvicorn.error", level="INFO") as log:
            self.send("tmr eveninh")
        request = json.loads(self.requests[0]["messages"][1]["content"])
        self.assertEqual(request["text"], "tmr evening")
        self.assertIn("received valid response", str(log.output))
        self.assertNotIn("tmr", str(log.output))
        self.assertFalse(self.writes())
        self.start()
        with patch.object(delivery_ai,"reserve",return_value=False):
            self.assertIn("evening", self.send("tmr eveinng")[0]["text"])
        self.assertEqual(len(self.requests),1)
        self.assertFalse(self.writes())

    def test_private_address_after_booking(self):
        self.start()
        self.send("tomorrow morning")
        self.send("yes")
        self.assertEqual(len(self.writes()),1)
        with patch.dict(os.environ, DELIVERY_AI_TRACE="true"), self.assertLogs("uvicorn.error", level="INFO") as log:
            self.send("can u change my address")
            for fragment in ("Testplace", "507128", "TestplaceWest", "4-34/1"):
                reply = self.send(fragment)[0]["text"]
                self.assertIn("city or the locality",reply)
                self.assertNotIn("choose a new time",reply.lower())
                self.assertFalse(self.data()["proposal_id"])
            self.assertNotIn("pincode",reply.lower())
            for value in ("Testplace", "507128", "4-34/1"):
                self.assertNotIn(value, self.client.get(self.ops).text)
                self.assertNotIn(value, str(log.output))
            self.send("locality")
            self.send("City: Testville")
            prompt = self.send("near school")[0]["text"]
        self.assertIn("4-34/1, TestplaceWest",prompt)
        self.assertNotIn("Mumbai",prompt)
        self.assertEqual(len(self.writes()),1)
        self.assertFalse(self.requests)
        self.send("yes")
        self.assertEqual(self.writes()[1],("address",dict(line1="4-34/1, TestplaceWest",
                         landmark="school", city="Testville", pincode="507128")))
        self.assertEqual(self.data()["booking"]["slot"], "morning")

    def test_model_can_interpret_a_second_request(self):
        self.start()
        self.send("tomorrow evening")
        self.send("yes")
        self.result.update(intent="prepaid", day="unknown", window="unknown")
        self.send("pls switch to online mode instead")
        self.assertEqual(len(self.requests),1)
        self.assertEqual(self.data()["proposed_action"], "prepaid")
        self.assertEqual(len(self.writes()),1)

    def test_repeat_cancellation_is_idempotent(self):
        self.start()
        self.send("cancel order")
        self.send("yes")
        self.send("cancel order")
        self.assertEqual(self.data()["state"], "resolved")
        self.assertEqual(self.data()["handled_by"], "bot")
        self.assertEqual(self.data()["outcome"], "rto")
        self.assertEqual(len(self.writes()),1)
        self.send("STOP")
        self.assertTrue(self.data()["stopped"])

    def test_house_first_then_city_and_locality(self):
        self.start()
        self.send("change my address")
        self.send("4-34/1")
        self.send("yes")
        self.assertFalse(self.writes())
        self.send("Sampletown")
        self.send("city")
        self.send("Locality: Test Square")
        self.send("near the school")
        self.send("999999")
        self.assertIsNone(self.data()["proposal_id"])
        self.send("400013")
        self.assertEqual(self.data()["proposed_action"], "address")
        self.send("yes")
        self.assertEqual(self.writes()[0][1]["city"], "Sampletown")
        self.assertEqual(self.writes()[0][1]["line1"], "4-34/1, Test Square")
        self.assertFalse(self.requests)
