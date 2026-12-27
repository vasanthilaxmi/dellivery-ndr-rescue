"""Model privacy and short-reply routing. Uses disposable PostgreSQL and fake HTTPS."""
import json
import os
import unittest
from unittest.mock import patch

import httpx

from backend import delivery_ai as ai
from tests import test_pilot


class ModelFilterTests(unittest.TestCase):
    def test_shorthand_and_typo_normalization(self):
        for message in ("tmr mng pls", "bro i dont want dis parcel", "kal evng bhej dena"):
            self.assertEqual(ai.outbound(message.upper()), message)
        self.assertEqual(ai.outbound("cud u dlvr tmr mornign"), "cud u deliver tmr morning")
        self.assertEqual(ai.outbound("paymnt lnk pls"), "payment lnk pls")
        self.assertIn("[hidden]", ai.outbound("pls deliver to PrivateTown tomorrow"))

    def test_local_only(self):
        for message in ("My name is SamplePerson", "9876543210", "my OTP is 434343",
                        "4-34, Mondikunta,507116", "meet me near the school",
                        "pls deliver to १२३ गली", "புதிய முகவரி ௧௨௩", "my awb is ABC123456",
                        "https://example.invalid/pay", "stop at the bus stop near town",
                        "reach me on nine eight seven six", "pls [NAME] deliver", "x"*351):
            self.assertFalse(ai.outbound(message), message)

    def test_contact_markers(self):
        self.assertEqual(ai.outbound("My name is Will, deliver tomorrow"), "[NAME] , deliver tomorrow")
        self.assertEqual(ai.outbound("Call me on +91 98765 43210"), "call me on [PHONE]")
        self.assertEqual(ai.outbound("my email is test@example.invalid, tmr evng"), "[EMAIL] , tmr evng")
        self.assertEqual(ai.outbound("my phone is 9988776655, tmr mng"), "[PHONE] , tmr mng")
        self.assertFalse(ai.outbound("my phone is 9876543210, flat 7 near temple"))

    def test_option_a_fuzzy_typos_and_multilingual_safety(self):
        self.assertEqual(ai.outbound("tommorrw evaning pls"), "tomorrow evening pls")
        self.assertEqual(ai.outbound("reschedul parcle for fridy aftrnoon"), "reschedule parcel for friday afternoon")
        self.assertEqual(ai.outbound("delivry prepiad paymnt link"), "delivery prepaid payment link")
        self.assertEqual(ai.outbound("naaliku kaalaila varuven"), "naaliku kaalaila varuven".replace("naaliku", "naalaiku"))
        self.assertEqual(ai.outbound("bhai parso shamm bhejdo"), "bhai parso shamm bhejdo")
        # Common Indian names and private towns must still be masked as [hidden]
        for token in ("Ramesh", "Suresh", "Priya", "Vikram", "Indiranagar", "Andheri", "SecretLocation"):
            self.assertIn("[hidden]", ai.outbound(f"pls deliver tomorrow evening {token}"), token)
        # Short message with 2/3 unknowns still stays local
        self.assertFalse(ai.outbound("deliver AlphaTown BetaTown"))


class ModelRouteTests(unittest.TestCase):
    start = test_pilot.Pilot.start
    send = test_pilot.Pilot.send
    data = test_pilot.Pilot.data
    tearDown = test_pilot.Pilot.tearDown

    def setUp(self):
        test_pilot.Pilot.setUp(self)
        self.requests = []
        self.result = dict(intent="reschedule", day="1", window="morning", language="en", question="")
        self.enterContext(patch.dict(os.environ, DELIVERY_AI="true", GROQ_API_KEY="dummy",
                                     GROQ_ROUTING="auto"))
        self.enterContext(patch.object(ai, "reserve", return_value=True))
        # Intercept the serialized HTTP body, including both tool and JSON requests.
        def fake_send(client, request, **kwargs):
            self.requests.append(json.loads(request.content))
            if "response_format" in self.requests[-1]:
                choice = dict(finish_reason="stop", message={"content":json.dumps(self.result)})
            else:
                call = dict(id="test", type="function", function=dict(
                    name="interpret_delivery", arguments=json.dumps(self.result)))
                choice = dict(finish_reason="tool_calls", message=dict(tool_calls=[call]))
            return httpx.Response(200, request=request, json={"choices":[choice]})
        self.enterContext(patch.object(httpx.HTTPTransport, "handle_request", fake_send))

    def last_input(self):
        self.assertTrue(self.requests)
        return json.loads(self.requests[-1]["messages"][1]["content"])

    def test_serialized_contact_fields_both_routes(self):
        for mode in ("auto", "structured"):
            with patch.dict(os.environ, GROQ_ROUTING=mode):
                self.start()
                self.send("My name is PrivatePerson, pls dlvr tmr mng, call me on 9876543210 or me@example.invalid")
                value = self.last_input()["text"]
                for marker in ("[NAME]", "[PHONE]", "[EMAIL]", "tmr mng"):
                    self.assertIn(marker, value)
                self.assertEqual(self.data()["proposed_action"], "reattempt")
                self.assertFalse(self.data()["booking"])
        for secret in ("PrivatePerson", "9876543210", "example.invalid", "DEMO-", "dummy"):
            self.assertNotIn(secret.lower(), json.dumps(self.requests).lower())
        self.assertEqual(len(self.requests), 2)

    def test_private_address_and_stopped_chat(self):
        self.start("ADDRESS_ISSUE")
        self.send("4-34, Mondikunta, 507116")
        self.send("near Old School")
        self.send("City: PrivateTown")
        self.send("STOP")
        self.send("bro tmr mng pls")
        self.assertFalse(self.requests)

    def test_informal_return_requires_confirmation(self):
        self.start()
        self.result.update(intent="return", day="unknown", window="unknown")
        self.send("bro i dont want dis parcel")
        self.assertEqual(self.last_input()["text"], "bro i dont want dis parcel")
        self.assertEqual(self.data()["proposed_action"], "rto")
        self.assertIsNone(self.data()["outcome"])
        self.send("yes")
        self.assertEqual(self.data()["outcome"], "rto")
        self.assertEqual(len(self.requests), 1)

    def test_unknown_word_cannot_create_proposal(self):
        self.start()
        self.send("pls dlvr to SecretLocation tmr mng")
        self.assertIn("[hidden]", self.last_input()["text"])
        self.assertNotIn("secretlocation", json.dumps(self.requests).lower())
        self.assertIsNone(self.data()["proposal_id"])

    def test_mixed_day_then_model_slot(self):
        self.start()
        self.send("tomorrow")
        self.assertFalse(self.requests)
        self.result.update(day="unknown")
        reply = self.send("mng pls bro")[0]["text"]
        self.assertEqual(self.last_input()["previous_day"], "2026-12-24")
        self.assertIn("morning", reply)
        self.assertEqual(self.data()["proposed_action"], "reattempt")
        self.assertFalse(self.data()["booking"])
        self.send("yes")
        self.assertEqual(self.data()["booking"], {"day":"2026-12-24", "slot":"morning"})

    def test_model_slot_then_day(self):
        self.start()
        self.result.update(day="unknown")
        self.send("mng pls bro")
        self.assertFalse(self.data()["proposal_id"])
        self.result.update(day="1", window="unknown")
        self.send("tmr pls bro")
        self.assertEqual(self.last_input()["previous_slot"], "morning")
        self.assertEqual(self.data()["proposed_action"], "reattempt")
        self.assertFalse(self.data()["booking"])

    def test_refused_time_never_becomes_return(self):
        for enabled in ("true", "false"):
            with patch.dict(os.environ, DELIVERY_AI=enabled):
                self.start()
                self.send("tomorrow morning")
                self.result.update(intent="return", day="unknown", window="unknown")
                self.send("I don't want morning")
                self.assertIsNone(self.data()["proposal_id"])
                self.send("yes")
                self.assertIsNone(self.data()["outcome"])
        self.assertEqual(len(self.requests), 1)

    def test_simple_turns_do_not_use_quota(self):
        self.start()
        self.send("tmr mng")
        self.assertEqual(self.data()["proposed_action"], "reattempt")
        self.send("yes")
        self.assertEqual(self.data()["booking"]["slot"], "morning")
        self.assertFalse(self.requests)

    def test_live_chat_probe_has_only_synthetic_data(self):
        with patch("builtins.print"), patch("dotenv.load_dotenv"):
            ai.self_check(chat=True)
        self.assertEqual(self.last_input()["text"], "bro cud u deliver tmr mng pls")
        self.assertEqual(len(self.requests), 1)
        self.assertEqual(self.q("SELECT count(*) FROM actions").fetchone()[0], 0)

    def test_address_lookup_uses_fixed_text(self):
        self.start("ADDRESS_ISSUE")
        self.send("Where is my parcel PrivateTown?")
        self.assertEqual(self.last_input()["text"], "Where is my shipment?")
        self.assertFalse(self.data()["proposal_id"])

    def test_model_sunday_keeps_morning_for_replacement(self):
        from datetime import date
        with patch("backend.slots.today", return_value=date(2026, 12, 26)):
            self.start()
            reply = self.send("bro cud u deliver after breakfast pls")[0]["text"]
            self.assertTrue(self.requests)
            self.assertIn("Sunday", reply)
            self.assertIsNone(self.data()["proposal_id"])
            self.send("Monday")
            self.assertEqual(self.data()["proposed_action"], "reattempt")
            self.assertFalse(self.data()["booking"])
            self.send("yes")
            self.assertEqual(self.data()["booking"], {"day":"2026-12-28","slot":"morning"})
