"""Regression cases for context switches and staff/customer separation."""
import json
import os
from datetime import date
import unittest
from unittest.mock import patch

from cryptography.fernet import Fernet
from fastapi.testclient import TestClient

from backend import delivery_ai, privacy
from backend.main import create_app
from tests import test_pilot


class FollowupTests(unittest.TestCase):
    def setUp(self):
        env = patch.dict(os.environ, {"DELIVERY_AI": "false", "PRODUCTION": "false"})
        env.start()
        self.addCleanup(env.stop)
        test_pilot.Pilot.setUp(self)

    tearDown = test_pilot.Pilot.tearDown
    start = test_pilot.Pilot.start
    send = test_pilot.Pilot.send
    data = test_pilot.Pilot.data

    def draft(self):
        raw = self.q("SELECT address_draft FROM conversations WHERE id=%s", (self.id,)).fetchone()[0]
        return json.loads(Fernet(self.secret).decrypt(bytes(raw)))

    def writes(self):
        return self.q("SELECT kind FROM actions WHERE conversation_id=%s AND status='succeeded'",
                      (self.id,)).fetchall()

    def test_decline_then_partial_address_and_complaint(self):
        self.start("ADDRESS_ISSUE")
        for refusal in ("nahi behungi", "nahi bhejungi", "I won't share my address"):
            self.assertNotIn("pincode", self.send(refusal)[0]["text"].lower())
            self.assertFalse(self.data()["stopped"])
        self.send("4-34, Mondikunta,500000")
        self.send("4-34, Mondikunta,507116")
        before = self.draft()
        self.assertEqual(before, {"line1":"4-34, Mondikunta","pincode":"507116"})
        for msg in ("are u getting what i am saying i provided the adress",
                    "why is it asking again", "hello", "yes"):
            self.send(msg)
            self.assertEqual(before, self.draft())
            self.assertIsNone(self.data()["proposal_id"])
        self.send("near school")
        self.assertNotIn("city", self.draft())
        self.assertFalse(self.writes())
        self.send("City: Testville")
        self.assertEqual(self.data()["proposed_action"], "address")
        self.send("yes")
        self.assertEqual(self.writes(), [("address",)])
        staff = self.client.get(self.ops)
        self.assertNotIn("Mondikunta", staff.text)
        self.assertNotIn("Testville", staff.text)
        events = [e["description"] for e in staff.json()["timeline"] if e["entry_type"]=="event"]
        self.assertLess(events.index("address_proposed"), events.index("customer_confirmed"))
        self.assertLess(events.index("customer_confirmed"), events.index("address_verified"))

    def test_payment_and_refusal_with_ai_enabled(self):
        with patch.dict(os.environ, {"DELIVERY_AI":"true","GROQ_API_KEY":"synthetic"}), patch.object(
            delivery_ai, "select", side_effect=AssertionError("unexpected model request")
        ) as select:
            self.start("COD_NOT_READY")
            for msg in ("thinking", "thiking", "soch raha hue"):
                self.assertNotIn("slot", self.send(msg)[0]["text"])
                self.assertFalse(self.data()["proposal_id"])
            for msg in ("online cash karlo", "online cash", "switch to online mode",
                        "switch to online mode cash payment"):
                self.send(msg)
                self.assertEqual(self.data()["proposed_action"], "prepaid")
                self.send("nahi")
                self.assertFalse(self.data()["proposal_id"])
                self.assertFalse(self.writes())
            self.send("online cash")
            self.send("Haan")
            self.assertEqual(self.writes(), [("prepaid",)])
            self.start("CUSTOMER_REFUSED")
            self.assertIn("household", self.send("i dont know")[0]["text"])
            self.assertFalse(self.data()["proposal_id"])
            for s in ("cacel", "cacncel order", "cancel it", "cancel order"):
                self.send(s)
                self.assertEqual(self.data()["proposed_action"], "rto")
                self.send("no")
                self.assertFalse(self.writes())
            self.assertIn("no confirmed return", self.send("is the order canceled")[0]["text"])
            self.send("cancel order")
            self.send("haaa")
            self.assertIn("confirmed a return", self.send("is the order canceled")[0]["text"])
            self.assertEqual(self.writes(), [("rto",)])
            select.assert_not_called()

    def test_change_of_mind_and_flexible_window(self):
        self.start("FUTURE_DELIVERY_REQUESTED")
        self.send("dont want it")
        self.assertEqual(self.data()["proposed_action"], "rto")
        self.send("no need of ur order")
        self.assertEqual(self.data()["proposed_action"], "rto")
        self.send("tmr evng")
        self.assertEqual(self.data()["proposed_action"], "reattempt")
        self.send("tomorrow")
        self.assertEqual(self.data()["requested_day"], "2026-12-24")
        self.send("anything works")
        proposal = self.data()["proposal_id"]
        self.assertTrue(proposal)
        self.send("anytime")
        self.assertEqual(proposal, self.data()["proposal_id"])
        self.assertFalse(self.writes())
        self.send("yes")
        self.assertEqual(self.data()["booking"], {"day":"2026-12-24","slot":"morning"})
        self.start()
        self.send("anytime")
        self.assertFalse(self.data()["proposal_id"])
        self.send("Sunday")
        self.send("anything works")
        self.assertFalse(self.data()["proposal_id"])

    def test_two_digit_message_ids_and_language_switch(self):
        self.start()
        for _ in range(3):
            self.send("thinking")
        self.send("tomorrow")
        self.assertEqual(self.q("SELECT max(id) FROM messages").fetchone()[0], 9)
        self.assertIn("2026-12-24", self.send("Please reply in English")[0]["text"])
        self.send("thinking")
        self.assertEqual(self.data()["requested_day"], "2026-12-24")
        self.send("evening")
        self.assertEqual(self.data()["proposed_action"], "reattempt")
        self.send("yes")
        self.assertEqual(self.data()["booking"], {"day":"2026-12-24","slot":"evening"})

    def test_unusable_model_question_follows_reason(self):
        self.start("COD_NOT_READY")
        answer = delivery_ai.Interpretation(intent="clarify", language="en", day="unknown",
                                           window="unknown", question="Which day and slot?")
        with patch.dict(os.environ, {"DELIVERY_AI":"true","GROQ_API_KEY":"synthetic"}), patch.object(
            delivery_ai, "reserve", return_value=True
        ), patch.object(delivery_ai, "select", return_value=(answer, None)) as select:
            body = self.send("can you help me")[0]["text"]
            self.assertEqual(select.call_args.args[0]["failure_reason"], "COD_NOT_READY")
            self.assertIn("payment", body)
            self.assertNotIn("slot", body)

    def test_private_values(self):
        for s in ["near school", "City: Testville", "test@example.invalid", "507116",
                  "4-34, Test Road", "https://example.invalid/pay"]:
            self.assertNotIn(s,privacy.safe_message(s,"customer",False))
        self.assertIn("hidden", privacy.safe_message("Can you help?", "customer", True))
        self.assertEqual("tomorrow",privacy.safe_message("tomorrow","customer",False))

    def test_staff_cannot_speak_or_opt_out_as_customer(self):
        self.start()
        invite = self.customer.headers["X-Chat-Ticket"]
        for headers in ({}, {"X-Chat-Ticket":invite}):
            self.assertEqual(self.client.get(self.url, headers=headers).status_code,403)
            for text in ["yes","cancel","STOP"]:
                self.assertEqual(self.client.post(self.url+"/messages",json={"text":text},
                                                  headers=headers).status_code,403)
        for text in ["cancel", "yes"]:
            self.assertEqual(self.client.post(self.ops+"/reply", json={"text":text}).status_code,409)
        self.assertEqual(self.q("SELECT count(*) FROM messages WHERE sender='customer'").fetchone()[0],0)
        self.client.post(self.ops+"/takeover", json={}).raise_for_status()
        for text in ["cancel", "yes", "morning"]:
            self.client.post(self.ops+"/reply", json={"text":text}).raise_for_status()
        self.assertEqual(self.client.post(self.ops+"/reply",json={"text":"STOP"}).status_code,422)
        self.assertFalse(self.data()["stopped"])
        self.assertFalse(self.data()["proposal_id"])
        self.assertEqual(self.q("SELECT count(*) FROM messages WHERE sender='ops'").fetchone()[0],3)
        self.assertFalse(self.writes())
        self.assertEqual(self.send("STOP"), [])
        self.assertTrue(self.data()["stopped"])
        self.assertEqual(self.client.post(self.ops+"/invite",json={}).status_code,409)
        self.assertEqual(self.client.post(self.ops+"/reply",json={"text":"ok"}).status_code,409)

    def test_invite_survives_restart_and_is_scoped(self):
        self.start()
        token = self.customer.headers["X-Chat-Ticket"]
        app = create_app(self.dsn,self.secret,False,web_key="",password="staff-password-123")
        with TestClient(app,base_url="https://testserver") as desk:
            desk.post("/api/login",json={"password":"staff-password-123"}).raise_for_status()
            self.assertEqual(desk.post(self.ops+"/invite",json={}).json()["ticket"],token)
        raw = self.q("SELECT encrypted_ticket FROM customer_invitations").fetchone()[0]
        self.assertNotIn(token.encode(), bytes(raw))
        self.start()
        self.assertNotEqual(self.customer.headers["X-Chat-Ticket"],token)
        self.assertEqual(self.customer.post(self.url+"/messages",json={"text":"STOP"},
                                            headers={"X-Chat-Ticket":token}).status_code,401)
        self.assertFalse(self.data()["stopped"])
        self.assertEqual(self.customer.post(self.ops+"/takeover",json={}).status_code,401)

    def test_new_year_and_weekend_day_and_slot_order(self):
        with patch("backend.slots.today",return_value=date(2026,12,26)), patch.dict(
            os.environ, {"DELIVERY_AI":"true", "GROQ_API_KEY":"synthetic"}
        ), patch.object(delivery_ai, "select",side_effect=ValueError("not needed")) as select:
            for first,second in [("mng","monday"),("Monday","morniing"),
                                 ("tmr mng","Monday"),("yesterday morning","day after tomorrow"),
                                 ("day after tomorrow","morning"),("morning","day after tomorrow")]:
                self.start("CUSTOMER_REFUSED")
                a = self.send(first)[0]["text"]
                self.assertFalse(self.data()["proposal_id"])
                if first.startswith("tmr"):
                    self.assertIn("Sunday", a)
                if first.startswith("yesterday"):
                    self.assertIn("passed", a)
                self.send(second)
                self.assertEqual(self.data()["proposed_action"], "reattempt",(first,second))
                self.assertFalse(self.writes())
                self.send("yes")
                self.assertEqual(self.data()["booking"],{"day":"2026-12-28","slot":"morning"})
            select.assert_not_called()

    def test_clear_return_and_date_correction(self):
        with patch.dict(os.environ, {"DELIVERY_AI":"true","GROQ_API_KEY":"synthetic"}), patch.object(
            delivery_ai,"select",side_effect=ValueError("wrong route")
        ) as select:
            for msg in ["cancel", "cacel order", "cancel order","i do not want this order","do not want the order"]:
                self.start("CUSTOMER_NOT_REACHABLE")
                self.send(msg)
                self.assertEqual(self.data()["proposed_action"],"rto", msg)
                self.assertFalse(self.writes())
                self.send("yes")
                self.send("yes")
                self.assertEqual(self.writes(), [("rto",)])
            self.start("CUSTOMER_REFUSED")
            self.send("cancel")
            self.send("tmr mng")
            self.send("yes")
            self.assertEqual(self.writes(),[("reattempt",)])
            select.assert_not_called()

    def test_multiple_independent_confirmations(self):
        self.start()
        self.send("tmr evng")
        self.send("yes")
        self.send("switch to prepaid")
        self.assertEqual(self.data()["proposed_action"],"prepaid")
        self.send("no")
        self.assertEqual(self.data()["outcome"],"reattempt")
        self.send("switch to prepaid")
        self.send("yes")
        self.assertEqual(self.data()["booking"]["slot"],"evening")
        self.send("switch to prepaid")
        self.assertFalse(self.data()["proposal_id"])
        self.send("ca u change slot to morning")
        self.assertEqual(self.data()["proposed_action"],"reattempt")
        self.assertEqual(self.data()["booking"]["slot"],"evening")
        self.send("yes")
        self.assertEqual(self.data()["booking"],{"day":"2026-12-24","slot":"morning"})
        self.assertEqual(self.data()["handled_by"],"bot")
        self.assertCountEqual(self.writes(),[("reattempt",),("prepaid",),("reattempt",)])
        self.send("cancel order")
        self.assertEqual(self.data()["handled_by"],"human")
        self.assertNotIn(("rto",),self.writes())

    def test_cash_shortage_and_slot_question(self):
        self.start("COD_NOT_READY")
        self.send("do not have money now")
        self.assertFalse(self.data()["proposal_id"])
        self.send("morning")
        self.send("Please reply in English")
        self.send("tomorrow")
        self.assertEqual(self.data()["proposed_action"],"reattempt")
        self.send("yes")
        self.assertEqual(self.data()["booking"],{"day":"2026-12-24","slot":"morning"})
        self.assertEqual(self.writes(), [("reattempt",)])

    def test_slot_context_does_not_cross_an_unrelated_action(self):
        self.start()
        self.send("morning")
        self.send("cancel order")
        self.send("tomorrow")
        self.assertIsNone(self.data()["proposal_id"])
        self.assertEqual(self.data()["requested_day"],"2026-12-24")
        self.send("afternoon")
        self.send("yes")
        self.assertEqual(self.data()["booking"]["slot"],"afternoon")

    def test_payment_changed_between_proposal_and_confirmation(self):
        from backend.tms import DemoTMS
        original = DemoTMS.respond
        self.start()
        self.send("switch to prepaid")
        self.assertEqual(self.data()["proposed_action"],"prepaid")
        requests = []
        def paid(courier, req):
            if req.method == "POST":
                requests.append(req.method)
            for item in courier.rows.values():
                item["shipment"]["payment_mode"] = "PREPAID"
            return original(courier, req)
        with patch.object(DemoTMS, "respond", paid):
            self.send("yes")
        self.assertEqual(requests,[])
        self.assertFalse(self.writes())
        self.assertEqual(self.data()["handled_by"],"human")

    def test_yes_is_not_an_action_receipt(self):
        self.start("CUSTOMER_NOT_REACHABLE")
        self.send("yes")
        self.assertFalse(self.writes())
        self.assertIn("Affirmative reply", self.client.get(self.ops).text)
        self.assertNotIn("customer_confirmed", self.client.get(self.ops).text)

    def test_single_case_other_actions(self):
        self.start("CUSTOMER_NOT_REACHABLE")
        self.send("switch to prepaid")
        self.send("yes")
        self.send("Flat 12, Lake Road, near Test Park, Mumbai, 400013")
        self.assertEqual(self.data()["proposed_action"],"address")
        self.send("yes")
        self.send("morning")
        self.send("tomorrow")
        self.send("yes")
        self.assertCountEqual(self.writes(),[("address",),("prepaid",),("reattempt",)])
        self.assertEqual(self.data()["handled_by"],"bot")
