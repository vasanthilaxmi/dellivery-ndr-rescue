"""Run against a disposable PostgreSQL database with TEST_DATABASE_URL set."""

import json
import os
import unittest
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from threading import Barrier, Lock
from uuid import uuid4

import httpx
import psycopg

from backend.recovery import accept_proposal, append_customer, dispatch, poll_delivery

ROOT = Path(__file__).resolve().parents[1]


class Sandbox:
    """Records actual HTTPX requests. A timeout happens AFTER a committed write."""

    def __init__(self):
        self.shipments = {}
        self.receipts = {}
        self.posts = []
        self.writes = Counter()
        self.drop = False
        self.fail_reads = 0
        self.lock = Lock()

    def __call__(self, request):
        with self.lock:
            parts = request.url.path.split("/")
            awb = parts[3]
            shipment = self.shipments.setdefault(
                awb, {"awb": awb, "status": "NDR", "timeline": []}
            )
            if request.method == "GET":
                if self.fail_reads:
                    self.fail_reads -= 1
                    return httpx.Response(500)
                return httpx.Response(200, json=shipment)
            key = request.headers["Idempotency-Key"]
            body = json.loads(request.content)
            self.posts.append((awb, key, body))
            if key not in self.receipts:
                self.receipts[key] = body
                if parts[4] == "reattempt":
                    shipment.update(
                        status="REATTEMPT_SCHEDULED",
                        next_attempt={k: body[k] for k in ("date", "slot")},
                    )
                    shipment["timeline"].append({"event": "REATTEMPT_SCHEDULED"})
                elif parts[4] == "opt-out":
                    shipment["opted_out"] = True
                else:
                    raise AssertionError(request.url)
                self.writes[awb] += 1
            if self.drop:
                self.drop = False
                raise httpx.ReadTimeout("Reply lost after commit", request=request)
            return httpx.Response(200, json=shipment)


class RecoveryTest(unittest.TestCase):
    def connect(self):
        return psycopg.connect(
            os.environ["TEST_DATABASE_URL"],
            autocommit=True,
            options="-c search_path=" + self.schema,
        )

    def setUp(self):
        self.schema = "ndr_test_" + uuid4().hex
        self.db = self.connect()
        self.addCleanup(self.db.close)
        self.q = self.db.execute
        self.q("CREATE SCHEMA " + self.schema)
        self.addCleanup(self.drop_schema)
        self.q((ROOT / "db/schema.sql").read_text(encoding="utf-8"))
        self.q("INSERT INTO tenants(tenant_id,tms_key_ciphertext) VALUES ('T','fake')")
        self.q("""INSERT INTO ndr_events (tenant_id,ndr_id,awb,phone_hash,reason_code,attempted_at)
            VALUES ('T','N1','A','contact','CUSTOMER_NOT_REACHABLE',now()),
                   ('T','N2','B','contact','ADDRESS_ISSUE',now())""")
        self.chat = self.q("""INSERT INTO conversations(tenant_id,ndr_id,awb,state)
            VALUES ('T','N1','A','awaiting_confirmation') RETURNING id""").fetchone()[0]
        self.proposal = self.q(
            """INSERT INTO actions(tenant_id,ndr_id,awb,conversation_id,kind,payload)
            VALUES ('T','N1','A',%s,'reattempt','{"date":"2026-12-23","slot":"evening","note":"Confirmed"}')
            RETURNING id""",
            (self.chat,),
        ).fetchone()[0]
        self.tms = Sandbox()
        self.client = httpx.Client(
            base_url="https://tms.invalid", transport=httpx.MockTransport(self.tms)
        )
        self.addCleanup(self.client.close)

    def drop_schema(self):
        self.q("ROLLBACK")
        self.q("DROP SCHEMA " + self.schema + " CASCADE")

    def send_yes(self, db, mid):
        key = accept_proposal(db, "T", self.chat, self.proposal, mid)
        return dispatch(db, self.client, "T", key) if key else "ignored"

    def test_lost_response_verified_by_get(self):
        self.tms.drop = True
        self.assertEqual(self.send_yes(self.db, "1"), "succeeded")
        self.assertEqual(len(self.tms.posts), 1)
        self.assertEqual(self.tms.writes["A"], 1)
        self.assertEqual(self.send_yes(self.db, "2"), "ignored")

    def test_lost_response_and_reads_same_key_on_retry(self):
        self.tms.drop = True
        self.tms.fail_reads = 2
        self.assertEqual(self.send_yes(self.db, "1"), "uncertain")
        self.assertEqual(self.q("SELECT state FROM conversations").fetchone()[0], "processing")
        self.assertEqual(dispatch(self.db, self.client, "T", self.proposal), "succeeded")
        self.assertEqual(len(self.tms.posts), 2)
        self.assertEqual(self.tms.posts[0], self.tms.posts[1])
        self.assertEqual(len(self.tms.shipments["A"]["timeline"]), 1)

    def test_two_yes_distinct_ids_concurrently(self):
        gate = Barrier(2, timeout=10)

        def answer(mid):
            with self.connect() as db:
                gate.wait()
                return self.send_yes(db, mid)

        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertCountEqual(
                list(pool.map(answer, ["one", "two"])), ["succeeded", "ignored"]
            )
        self.assertEqual(self.q("SELECT count(*) FROM messages").fetchone()[0], 2)
        self.assertEqual(len(self.tms.posts), 1)
        self.assertEqual(self.tms.writes["A"], 1)
        self.assertEqual(
            self.q("SELECT count(*) FROM actions WHERE status='succeeded'").fetchone()[0],
            1,
        )

    def test_stop_two_awbs_only_one_chat(self):
        append_customer(self.db, "T", self.chat, "STOP", "s1")
        self.assertIsNone(append_customer(self.db, "T", self.chat, "STOP", "s1"))
        jobs = self.q(
            "SELECT id,conversation_id FROM actions WHERE kind='opt_out' ORDER BY awb"
        ).fetchall()
        self.assertEqual([j[1] for j in jobs], [self.chat, None])
        for key, _ in jobs:
            self.assertEqual(dispatch(self.db, self.client, "T", key), "succeeded")
        self.assertEqual(self.tms.writes, {"A": 1, "B": 1})
        self.assertTrue(all(self.tms.shipments[a]["opted_out"] for a in ["A", "B"]))
        self.assertEqual(self.send_yes(self.db, "late"), "ignored")
        self.q("""INSERT INTO ndr_events (tenant_id,ndr_id,awb,phone_hash,reason_code,attempted_at)
            VALUES ('T','N3','C','contact','ADDRESS_ISSUE',now()),
                   ('T','N4','B','contact','ADDRESS_ISSUE',now())""")
        self.assertEqual(
            self.q(
                "SELECT awb FROM actions WHERE kind='opt_out' AND status='pending'"
            ).fetchall(),
            [("C",)],
        )

    def test_brand_and_cost_inputs(self):
        self.q("INSERT INTO brand_config(tenant_id,brand) VALUES ('T','Pilot')")
        self.assertIn("hi", self.q("SELECT languages FROM brand_config").fetchone()[0])
        self.q("""INSERT INTO timeline_events(tenant_id,awb,ndr_id,event_type,actor,details)
            VALUES ('T','A','N1','llm_usage','ai',
            '{"model":"mock","input_tokens":10,"output_tokens":5,"cost_inr":0.02}')""")
        self.assertEqual(
            str(
                self.q(
                    "SELECT sum((details->>'cost_inr')::numeric) FROM timeline_events WHERE event_type='llm_usage'"
                ).fetchone()[0]
            ),
            "0.02",
        )
        with self.assertRaises(psycopg.errors.CheckViolation):
            self.q("""INSERT INTO timeline_events(tenant_id,awb,ndr_id,event_type,actor)
                VALUES ('T','A','N1','llm_usage','ai')""")

    def test_duplicate_message_has_no_side_effects(self):
        append_customer(self.db, "T", self.chat, "Hello", "m1")
        self.assertIsNone(append_customer(self.db, "T", self.chat, "Hello", "m1"))
        self.assertEqual(self.q("SELECT version FROM conversations").fetchone()[0], 1)
        self.assertEqual(self.q("SELECT count(*) FROM messages").fetchone()[0], 1)

    def test_only_later_verified_delivery_counts(self):
        self.send_yes(self.db, "1")

        def poll():
            return poll_delivery(self.db, self.client, "T", "A")

        self.assertFalse(poll())
        shipment = self.tms.shipments["A"]
        shipment["status"] = "DELIVERED"
        self.assertFalse(poll())
        self.q(
            "UPDATE actions SET completed_at=now() - interval '2 minutes' WHERE status='succeeded'"
        )
        now = datetime.now(timezone.utc)
        shipment["timeline"].append(
            {"event": "DELIVERED", "at": (now - timedelta(days=1)).isoformat()}
        )
        self.assertFalse(poll())
        shipment["timeline"].append(
            {"event": "DELIVERED", "at": (now - timedelta(minutes=1)).isoformat()}
        )
        self.assertTrue(poll())
        self.assertFalse(poll())
        self.assertEqual(self.q("SELECT awb FROM rescued_shipments").fetchall(), [("A",)])
