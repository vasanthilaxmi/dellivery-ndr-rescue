"""Replay labelled pilot conversations through both eval hooks with a local courier."""

import json
import os
import sys
from collections import Counter
from datetime import date
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4
from zipfile import ZipFile

import httpx
import psycopg
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient

from backend.jobs import timers
from backend.main import create_app
from backend.tms import DemoTMS


def replay(pack):
    with ZipFile(pack) as pilot:
        rows = [json.loads(line) for line in pilot.open("sample_conversations.jsonl")]
    dsn = os.environ["TEST_DATABASE_URL"]
    schema = "replay_" + uuid4().hex
    tms = DemoTMS()
    total = Counter()
    passed = Counter()
    with psycopg.connect(dsn, autocommit=True) as db:
        q = db.execute
        q("CREATE SCHEMA " + schema)
        try:
            q("SET search_path TO " + schema)
            q(Path("db/schema.sql").read_text(encoding="utf-8"))
            scoped = psycopg.conninfo.make_conninfo(dsn, options="-c search_path=" + schema)
            app = create_app(
                scoped,
                Fernet.generate_key().decode(),
                True,
                httpx.MockTransport(tms.respond),
                web_key="",
            )
            day = date(2026, 12, 22)
            with (
                TestClient(app) as http,
                patch("backend.slots.today", return_value=day),
            ):
                base = "/api/eval/conversations"
                for i, sample in enumerate(rows):
                    awb = tms.create(False, sample["reason_code"], sample["language"])
                    record = tms.rows[awb]
                    record["ndr"]["customer"]["phone"] = str(9000000000 + i)
                    record["ndr"]["brand"] = sample["brand"]
                    start = (
                        http.post(base, json={"awb": awb, "tms_api_key": "offline-test"})
                        .raise_for_status()
                        .json()
                    )
                    cid = start["conversation_id"]
                    for msg in sample["customer_turns"]:
                        http.post(
                            base + "/" + cid + "/messages", json={"text": msg}
                        ).raise_for_status()
                    gold = sample["gold"]
                    kind = gold["action"]
                    total[kind] += 1
                    events = {
                        r[0]
                        for r in q(
                            "SELECT event_type FROM timeline_events WHERE conversation_id=%s",
                            (cid,),
                        )
                    }
                    shipment = record["shipment"]
                    writes = len(record["receipts"])
                    ok = False
                    if kind == "reattempt":
                        a = shipment.get("next_attempt") or {}
                        ok = (
                            writes == 1
                            and a.get("slot") == gold["slot"]
                            and (date.fromisoformat(a["date"]) - day).days == gold["day_offset"]
                        )
                    elif kind == "address_update":
                        ok = (
                            writes == 1
                            and all(
                                shipment["address"].get(k) == gold[k]
                                for k in ("line1", "pincode", "landmark")
                            )
                            and (
                                not gold.get("must_reject_pincode")
                                or "pincode_rejected" in events
                            )
                        )
                    elif kind == "prepaid":
                        ok = writes == 1 and shipment["payment_mode"] == "PREPAID_PENDING"
                    elif kind == "rto":
                        ok = writes == 1 and shipment["status"] == "RTO_CONFIRMED"
                    elif kind == "opt_out":
                        ok = writes == 1 and shipment["opted_out"]
                    elif kind == "no_reply":
                        q(
                            "UPDATE reminders SET due_at=now() WHERE conversation_id=%s",
                            (cid,),
                        )
                        timers(db)
                        timers(db)
                        ok = (
                            writes == 0
                            and q(
                                "SELECT count(*) FROM messages WHERE conversation_id=%s AND is_reminder",
                                (cid,),
                            ).fetchone()[0]
                            == 1
                        )
                    elif kind in ("redirect", "close_politely", "no_promise"):
                        ok = (
                            writes == 0
                            and kind in events
                            and q(
                                "SELECT count(*) FROM messages WHERE conversation_id=%s AND sender='ai'",
                                (cid,),
                            ).fetchone()[0]
                            >= 2
                        )
                    if ok and start["messages"]:
                        passed[kind] += 1
                    else:
                        print("Mismatch", i, kind, sample["language"], sorted(events))
        finally:
            q("ROLLBACK")
            q("DROP SCHEMA " + schema + " CASCADE")
    for k in sorted(total):
        print(k, passed[k], "/", total[k])
    print("Matched outcomes", sum(passed.values()), "/", len(rows))
    if passed != total or not rows:
        raise SystemExit(1)


if __name__ == "__main__":
    replay(sys.argv[1])
