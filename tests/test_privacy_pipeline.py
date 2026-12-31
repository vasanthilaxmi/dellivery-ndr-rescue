"""Unit tests for multi-layer PII masking, 7-language normalization, script-aware NER, and outbound payload validation."""

import sys
import types
import unittest
from datetime import date

# Allow running pure-Python privacy/NER unit tests even when optional DB/HTTP deps are absent.
if "httpx" not in sys.modules:
    httpx_stub = types.ModuleType("httpx")
    httpx_stub.HTTPError = Exception
    httpx_stub.Client = object
    sys.modules["httpx"] = httpx_stub

if "psycopg" not in sys.modules:
    psycopg_stub = types.ModuleType("psycopg")
    rows_stub = types.ModuleType("psycopg.rows")
    rows_stub.dict_row = object()
    types_stub = types.ModuleType("psycopg.types")
    json_stub = types.ModuleType("psycopg.types.json")
    json_stub.Jsonb = lambda v: v
    sys.modules["psycopg"] = psycopg_stub
    sys.modules["psycopg.rows"] = rows_stub
    sys.modules["psycopg.types"] = types_stub
    sys.modules["psycopg.types.json"] = json_stub

from backend import address, conversation as conv, delivery_ai as ai, delivery_tools, dialogue, followup, ner, privacy, slots


class PrivacyPipelineTests(unittest.TestCase):
    def test_pre_masking_temporal_extraction_preserves_constraints(self):
        # Constrained clock times must NOT become an unrestricted 'evening' slot
        self.assertEqual(slots.extract_temporal_for_model("deliver after 6 PM"), "deliver after [TIME_CONSTRAINT]")
        self.assertEqual(slots.extract_temporal_for_model("deliver before 11 am"), "deliver before [TIME_CONSTRAINT]")
        self.assertEqual(slots.clock_window("deliver after 6 PM")[1], "unclear")

        # Unconstrained clock times map cleanly to their window
        self.assertEqual(slots.extract_temporal_for_model("deliver at 7 PM"), "deliver at evening")
        self.assertEqual(slots.extract_temporal_for_model("రేపు సాయంత్రం"), "tomorrow evening")

        # Works regardless of NER availability (both outbound() and redact_with_layers())
        self.assertEqual(ai.outbound("deliver after 6 PM"), "deliver after [TIME_CONSTRAINT]")
        self.assertEqual(privacy.redact_with_layers("deliver after 6 PM tomorrow"), "deliver after [TIME_CONSTRAINT] tomorrow")
        # Privacy validation is not weakened: literal brackets or leftover digits are still blocked
        self.assertEqual(ai.outbound("deliver [TIME_CONSTRAINT]"), "")
        self.assertEqual(ai.outbound("call 9876543210 after 6 PM"), "call [PHONE] after [TIME_CONSTRAINT]")
        self.assertEqual(ai.outbound("deliver 1234 after 6 PM"), "")

    def test_seven_language_normalization_and_telugu_support(self):
        today = date(2026, 12, 31)
        # Latin script: English, Hinglish, Romanized Tamil, Romanized Telugu
        self.assertEqual(ner.detect_script("deliver tomorrow evening"), "latin")
        self.assertEqual(ner.detect_script("kal shaam ko bhejdo"), "latin")
        self.assertEqual(ner.detect_script("naalaiku maalai anuppunga"), "latin")
        self.assertEqual(ner.detect_script("repu sayantram pampandi"), "latin")
        self.assertTrue(slots.roman_telugu("repu sayantram pampandi"))
        self.assertTrue(slots.yes("avunu"))
        self.assertTrue(slots.yes("అవును"))
        self.assertEqual(slots.scheduling_words("repu sayantram"), "tomorrow evening")
        self.assertEqual(slots.parse_request("రేపు సాయంత్రం", today), (date(2027, 1, 1), "evening"))
        self.assertEqual(slots.parse_request("tommorow evening", today), (date(2027, 1, 1), "evening"))

        # Native Indic scripts: Hindi, Tamil, Telugu
        self.assertEqual(ner.detect_script("कल शाम को भेजें"), "indic")
        self.assertEqual(ner.detect_script("நாளை மாலை அனுப்புங்கள்"), "indic")
        self.assertEqual(ner.detect_script("రేపు సాయంత్రம் పంపండి"), "indic")
        self.assertEqual(slots.language("రేపు సాయంత్రం", "en"), "te")
        self.assertEqual(slots.language("repu sayantram", "en"), "te")
        self.assertEqual(slots.requested_language("తెలుగులో మాట్లాడండి"), "te")

        # Complete Telugu templates across dialogue, slots, followup, address, delivery_tools
        self.assertIn("డెలివరీ", dialogue.opening("te", "CUSTOMER_NOT_REACHABLE"))
        self.assertIn("అవును", dialogue.prompt("te", "prepaid", {}))
        self.assertIn("పిన్‌కోడ్", address.missing({"line1": "12 MG Road"}, "te"))
        self.assertTrue(followup.line("te", "unsure"))
        self.assertTrue(delivery_tools.render("covered", "te", today))

    def test_telugu_opt_out_and_false_positive_protection(self):
        for phrase in ("మెసేజ్ పంపకండి", "మెసేజెస్ ఆపండి", "సంప్రదించకండి", "message pampakandi", "messages aapandi", "calls vaddu"):
            self.assertTrue(dialogue.stop(phrase), phrase)
        # Must NOT false-positive on date/parcel refusals or landmarks
        for non_stop in ("repu vaddu", "parcel vaddu", "bus stop ke paas", "cancel"):
            self.assertFalse(dialogue.stop(non_stop), non_stop)

    def test_comma_separated_mixed_address_and_scheduling(self):
        today = date(2026, 12, 31)
        addr, payload = conv.combined("Flat 12, MG Road, Mumbai 400013, tomorrow evening", today)
        self.assertEqual(addr, "Flat 12, MG Road, Mumbai 400013")
        self.assertEqual(payload["date"], "2027-01-01")
        self.assertEqual(payload["slot"], "evening")

        # Must NOT split legitimate address components after PIN
        addr2, payload2 = conv.combined("Flat 12, MG Road, 400013, Mumbai", today)
        self.assertIsNone(payload2)
        self.assertIn("Mumbai", addr2)

    def test_live_tms_db_customer_token_masking(self):
        shipment = {
            "awb": "AWB123",
            "customer": {"name": "Kiran Rao", "phone": "+91 9876543210"},
            "address": {
                "line1": "Flat 42, Jubilee Hills",
                "landmark": "Near Apollo",
                "city": "Hyderabad",
                "pincode": "500033",
            },
        }
        masked = privacy.redact_with_layers(
            "Kiran Rao here, deliver to Jubilee Hills after 6 PM, call 9876543210",
            shipment=shipment,
        )
        self.assertIn("[NAME]", masked)
        self.assertIn("[ADDRESS]", masked)
        self.assertIn("[PHONE]", masked)
        self.assertIn("[TIME_CONSTRAINT]", masked)
        self.assertNotIn("Kiran", masked)
        self.assertNotIn("Jubilee", masked)
        self.assertNotIn("9876543210", masked)

    def test_script_aware_ner_and_uncertain_fallback(self):
        latin_runner = lambda text: [
            {"entity_group": "PER", "score": 0.92, "start": text.index("Arjun"), "end": text.index("Arjun") + 5}
        ] if "Arjun" in text else []
        address_runner = lambda text: []
        masked = ai.sanitize_for_model(
            "Give it to Arjun at hostel gate after 6 PM",
            ner_runners={"latin": latin_runner, "address": address_runner},
        )
        self.assertIn("[NAME]", masked)
        self.assertIn("[TIME_CONSTRAINT]", masked)
        self.assertIn("hostel", masked)
        self.assertNotIn("[hidden]", masked)
        self.assertNotIn("Arjun", masked)

        low_conf_runner = lambda text: [
            {"entity_group": "PER", "score": 0.40, "start": 0, "end": 5}
        ]
        self.assertEqual(
            ai.sanitize_for_model("Rohan maybe", ner_runners={"latin": low_conf_runner, "address": address_runner}),
            "",
        )

    def test_full_outbound_payload_privacy_gate(self):
        shipment = {"customer": {"name": "Meera Nair", "phone": "9988776655"}, "address": {"city": "Kochi"}}
        good_payload = {
            "text": "deliver after [TIME_CONSTRAINT]",
            "language": "en",
            "pending": "reattempt",
            "failure_reason": "CUSTOMER_NOT_REACHABLE",
            "previous_day": "2026-12-24",
            "previous_slot": "evening",
            "history": [
                {"role": "assistant", "text": "Which day works?"},
                {"role": "customer", "text": "[NAME] wants tomorrow"},
            ],
        }
        self.assertTrue(ai.validate_outbound_payload(good_payload, shipment=shipment))

        bad_history = {**good_payload, "history": [{"role": "customer", "text": "call 9988776655"}]}
        self.assertFalse(ai.validate_outbound_payload(bad_history, shipment=shipment))

        bad_customer = {**good_payload, "text": "deliver in Kochi"}
        self.assertFalse(ai.validate_outbound_payload(bad_customer, shipment=shipment))


if __name__ == "__main__":
    unittest.main()
