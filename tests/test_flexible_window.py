"""Flexible delivery requests use the local calendar and require confirmation."""
from datetime import date, datetime
import unittest
from unittest.mock import patch

from backend import followup, slots
from tests import test_delivery_context as base


class FlexibleWindow(unittest.TestCase):
    tearDown = base.DeliveryContext.tearDown
    start = base.DeliveryContext.start
    send = base.DeliveryContext.send
    data = base.DeliveryContext.data
    writes = base.DeliveryContext.writes

    def setUp(self):
        base.DeliveryContext.setUp(self)
        self.enterContext(patch.object(slots, "today", return_value=date(2026, 12, 26)))
        self.clock = self.enterContext(patch.object(slots, "datetime", wraps=datetime))
        self.at(14)
        self.start("FUTURE_DELIVERY_REQUESTED")

    def at(self, hour):
        self.clock.now.return_value = datetime(2026, 12, 26, hour, tzinfo=slots.IST)

    def test_flexible_first_survives_sunday_and_repetition(self):
        self.result.update(day="unknown", window="unknown",
                           question="Which day would you like the delivery after work?")
        self.send("bro cud u dlvr after wrk pls")
        self.assertIn("Which day", self.send("anytime works")[0]["text"])
        self.assertIn("Sunday", self.send("tmr")[0]["text"])
        self.assertIsNone(self.data()["proposal_id"])
        self.assertIn("2026-12-26, evening", self.send("sat")[0]["text"])
        proposal = self.data()["proposal_id"]
        self.assertTrue(proposal)
        self.assertIn("reply Yes", self.send("anytime works")[0]["text"])
        self.assertEqual(proposal, self.data()["proposal_id"])
        self.assertFalse(self.writes())
        self.assertEqual(len(self.requests), 1)
        self.send("Yes")
        self.assertEqual(self.data()["booking"], {"day": "2026-12-26", "slot": "evening"})
        self.assertEqual(len(self.writes()), 1)

    def test_day_first_then_flexible(self):
        self.send("sat")
        self.assertIn("2026-12-26, evening", self.send("anytime works for me")[0]["text"])
        self.assertFalse(self.requests)
        self.assertFalse(self.writes())

    def test_last_window_has_started(self):
        self.at(17)
        self.send("today")
        reply = self.send("anytime")[0]["text"]
        self.assertNotIn("2026-12-26", reply)
        self.assertIn("2026-12-28", reply)
        self.assertIsNone(self.data()["proposal_id"])
        self.assertIn("2026-12-28, morning", self.send("28th")[0]["text"])
        self.assertFalse(self.writes())

    def test_delayed_confirmation_needs_new_approval(self):
        self.at(10)
        self.send("today")
        self.assertIn("afternoon", self.send("anything works")[0]["text"])
        original = self.data()["proposal_id"]
        self.at(12)
        self.assertIn("evening", self.send("yes")[0]["text"])
        self.assertNotEqual(original, self.data()["proposal_id"])
        self.assertFalse(self.writes())
        self.at(18)
        self.assertIn("2026-12-28", self.send("yes")[0]["text"])
        self.assertIsNone(self.data()["proposal_id"])
        self.assertFalse(self.writes())

    def test_explicit_choice_overrides_flexibility(self):
        self.send("anytime")
        self.assertIn("2026-12-28, afternoon", self.send("mon afternoon")[0]["text"])
        self.assertFalse(self.writes())
        self.send("yes")
        self.assertEqual(self.data()["booking"], {"day": "2026-12-28", "slot": "afternoon"})

    def test_delivery_verb_keeps_flexible_preference_with_ai_enabled(self):
        self.start("CUSTOMER_NOT_REACHABLE")
        self.result.update(intent="clarify", day="unknown", window="unknown",
                           language="hinglish", question="")
        question = self.send("kabhi bhi bhej do")[0]["text"]
        self.assertIn("2026-12-28", question)
        self.assertFalse(self.requests)
        self.assertIsNone(self.data()["proposal_id"])
        self.assertIn("2026-12-28", self.send("monday")[0]["text"])
        self.assertTrue(self.data()["proposal_id"])
        self.assertFalse(self.writes())
        self.send("yes")
        self.assertEqual(self.data()["booking"], {"day": "2026-12-28", "slot": "morning"})
        self.assertEqual(len(self.writes()), 1)

    def test_delivery_verb_with_day_already_given(self):
        self.send("today")
        reply = self.send("please deliver it anytime")[0]["text"]
        self.assertIn("2026-12-26, evening", reply)
        self.assertFalse(self.requests)
        self.assertFalse(self.writes())

    def test_flexibility_requires_a_standalone_preference(self):
        for text in ("send it whenever", "bhej do kabhi bhi", "koi bhi slot bhej dena",
                     "कभी भी भेज दो", "எப்போது வேண்டுமானாலும் அனுப்புங்கள்"):
            self.assertTrue(followup.flexible(text), text)
        for text in ("do not deliver anytime", "kabhi bhi mat bhejna", "send it anytime after 6",
                     "deliver anytime tomorrow", "anytime except morning", "send it anywhere",
                     "STOP", "please send it to Flat 8", "please deliver it"):
            self.assertFalse(followup.flexible(text), text)
