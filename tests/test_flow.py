import json
import os
import unittest
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from threading import Barrier
from unittest.mock import patch

import httpx
import psycopg
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from psycopg.types.json import Jsonb

from backend.main import create_app
from tests.test_recovery import ROOT, Sandbox


class Flow(unittest.TestCase):
    def setUp(self):
        dsn = os.environ["TEST_DATABASE_URL"]
        self.db = psycopg.connect(dsn, autocommit=True)
        self.addCleanup(self.db.close)
        self.q = self.db.execute
        self.schema = "flow_" + uuid.uuid4().hex
        self.q("CREATE SCHEMA " + self.schema)
        self.addCleanup(self.cleanup)
        self.q("SET search_path TO " + self.schema)
        self.q((ROOT / "db/schema.sql").read_text(encoding="utf-8"))
        self.tms = Sandbox()

        def route(req):
            if req.url.path == "/v1/ndr":
                self.assertEqual(req.headers["Authorization"], "Bearer test-credential")
                return httpx.Response(
                    200,
                    json={
                        "data": [
                            dict(
                                ndr_id="N",
                                awb="A",
                                attempted_at="2026-12-22T06:00:00Z",
                                reason_code="CUSTOMER_NOT_REACHABLE",
                                customer={
                                    "phone": "0000000000",
                                    "preferred_language": None,
                                },
                            )
                        ]
                    },
                )
            return self.tms(req)

        test_dsn = psycopg.conninfo.make_conninfo(dsn, options="-c search_path=" + self.schema)
        self.app = create_app(
            test_dsn,
            Fernet.generate_key().decode(),
            True,
            httpx.MockTransport(route),
            web_key="",
        )
        self.client = TestClient(self.app)
        self.addCleanup(self.client.close)
        clock = patch("backend.slots.today", return_value=date(2026, 12, 22))
        clock.start()
        self.addCleanup(clock.stop)
        self.path = "/api/eval/conversations"
        start = self.client.post(self.path, json={"awb": "A", "tms_api_key": "test-credential"})
        self.assertEqual(start.status_code, 200)
        self.chat = start.json()["conversation_id"]
        self.assertEqual(len(start.json()["messages"]), 1)

    def cleanup(self):
        self.q("ROLLBACK")
        self.q("DROP SCHEMA " + self.schema + " CASCADE")

    def send(self, text, **params):
        res = self.client.post(
            self.path + "/" + self.chat + "/messages", json={"text": text, **params}
        )
        self.assertEqual(res.status_code, 200, res.text)
        return res.json()["messages"]

    def test_eval_loss_repeat_and_timeline(self):
        self.tms.drop = True
        self.send("Kal shaam", external_id="incoming-1")
        self.assertFalse(self.tms.posts)
        self.assertEqual(self.send("Kal shaam", external_id="incoming-1"), [])
        self.send("Haan")
        self.send("Yes")
        self.assertEqual(len(self.tms.posts), 1)
        self.assertEqual(self.tms.posts[0][2]["date"], "2026-12-23")
        self.assertEqual(self.tms.posts[0][2]["slot"], "evening")
        self.assertEqual(self.client.get("/api/chat/" + self.chat).status_code, 401)
        history = {
            "state": self.q(
                "SELECT state FROM conversations WHERE id=%s", (self.chat,)
            ).fetchone()[0],
            "timeline": [
                {"description": d, "entry_type": k}
                for d, k in self.q(
                    "SELECT description,entry_type FROM shipment_timeline ORDER BY occurred_at,entry_type,entry_id"
                )
            ],
        }
        events = [e["description"] for e in history["timeline"] if e["entry_type"] != "message"]
        self.assertEqual(
            events,
            [
                "NDR_RECEIVED",
                "chat_started",
                "slot_proposed",
                "customer_confirmed",
                "write_unverified",
                "reattempt_verified",
            ],
        )
        self.assertEqual(history["state"], "resolved")
        self.assertNotIn("test-credential", json.dumps(history))

    def test_concurrent_confirmation(self):
        self.send("tomorrow morning")
        gate = Barrier(2, timeout=8)

        def confirm(mid):
            gate.wait()
            return self.send("Yes", external_id=mid)

        with ThreadPoolExecutor(max_workers=2) as pool:
            list(pool.map(confirm, ["a", "b"]))
        self.assertEqual(len(self.tms.posts), 1)

    def test_decline_or_stale_yes_does_not_book(self):
        self.send("tomorrow morning")
        old = self.q("SELECT id FROM actions").fetchone()[0]
        self.send("tomorrow evening")
        self.send("yes", proposal_id=str(old))
        self.send("no")
        self.send("yes")
        self.send("2026-12-27 morning")
        self.send("yes")
        self.assertFalse(self.tms.posts)

    def test_stop_before_confirmation(self):
        self.send("tomorrow morning")
        self.assertEqual(self.send("STOP"), [])
        self.assertEqual(self.send("yes"), [])
        self.assertEqual(len(self.tms.posts), 1)
        self.assertTrue(self.tms.shipments["A"]["opted_out"])

    def insert(self, kind, status, payload, parent=None):
        return self.q(
            """INSERT INTO actions(tenant_id,ndr_id,awb,conversation_id,kind,status,payload,
                             replaces_action_id,confirmed_at,completed_at)
            SELECT tenant_id,ndr_id,awb,id,%s,%s,%s,%s,
                   CASE WHEN %s::text='proposed' THEN NULL ELSE now() END,
                   CASE WHEN %s::text='succeeded' THEN now() ELSE NULL END
            FROM conversations WHERE id=%s RETURNING id""",
            (kind, status, Jsonb(payload), parent, status, status, self.chat),
        ).fetchone()[0]

    def test_two_address_corrections_and_invalid_replacements(self):
        first = dict(
            line1="1 Test Street",
            landmark="Test building",
            city="Mumbai",
            pincode="400013",
        )
        old = self.insert("address", "succeeded", first)
        for data in [first, dict(first, note="extra"), dict(first, line1="")]:
            with self.assertRaises(psycopg.errors.CheckViolation):
                self.insert("address", "proposed", data, old)
        for house in ("2", "3"):
            data = dict(first, line1=house + " Test Street")
            updated = self.insert("address", "proposed", data, old)
            self.assertIsNone(
                self.q("SELECT confirmed_at FROM actions WHERE id=%s", (updated,)).fetchone()[0]
            )
            self.q(
                "UPDATE actions SET status='pending',confirmed_at=now() WHERE id=%s",
                (updated,),
            )
            self.q(
                "UPDATE actions SET status='succeeded',completed_at=now() WHERE id=%s",
                (updated,),
            )
            with self.assertRaises(psycopg.errors.UniqueViolation):
                self.insert("address", "proposed", dict(first, line1="4 Test Street"), old)
            old = updated

    def test_decisions_both_directions(self):
        for first, second in [("reattempt", "rto"), ("rto", "reattempt")]:
            for status in ["proposed", "pending", "uncertain", "succeeded"]:
                with self.db.transaction(force_rollback=True):
                    self.insert(first, status, {})
                    with self.assertRaises(psycopg.errors.UniqueViolation):
                        with self.db.transaction():
                            self.insert(second, "succeeded", {})

    def test_racing_opposite_decisions(self):
        gate = Barrier(2, timeout=8)

        def decide(kind):
            with psycopg.connect(
                os.environ["TEST_DATABASE_URL"],
                autocommit=True,
                options="-c search_path=" + self.schema,
            ) as db:
                gate.wait()
                try:
                    db.execute(
                        """INSERT INTO actions(tenant_id,ndr_id,awb,conversation_id,kind,status,
                    payload,confirmed_at,completed_at) SELECT tenant_id,ndr_id,awb,id,%s,
                    'succeeded','{}',now(),now() FROM conversations""",
                        (kind,),
                    )
                    return "saved"
                except psycopg.errors.UniqueViolation:
                    return "blocked"

        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertCountEqual(
                list(pool.map(decide, ["rto", "reattempt"])), ["saved", "blocked"]
            )
