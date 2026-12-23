"""Run from the project root with python -m tests.replay_reattempts PATH_TO_PILOT_ZIP."""

import json
import os
import sys
from datetime import date
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4
from zipfile import ZipFile

import httpx
import psycopg
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient

from backend.main import create_app
from tests.test_recovery import ROOT, Sandbox


def replay(pack):
    with ZipFile(pack) as pilot:
        samples = [json.loads(line) for line in pilot.open("sample_conversations.jsonl")]
    cases = {
        f"CASE{i}": sample
        for i, sample in enumerate(samples)
        if sample["gold"]["action"] == "reattempt"
    }
    sandbox = Sandbox()

    def route(request):
        if request.url.path != "/v1/ndr":
            return sandbox(request)
        awb = request.url.params["awb"]
        case = cases[awb]
        return httpx.Response(
            200,
            json={
                "data": [
                    dict(
                        ndr_id="N" + awb,
                        awb=awb,
                        brand=case["brand"],
                        attempted_at="2026-12-22T06:00:00Z",
                        reason_code=case["reason_code"],
                        customer={
                            "phone": "0000000000",
                            "preferred_language": case["language"],
                        },
                    )
                ]
            },
        )

    dsn = os.environ["TEST_DATABASE_URL"]
    schema = "replay_" + uuid4().hex
    with psycopg.connect(dsn, autocommit=True) as db:
        db.execute("CREATE SCHEMA " + schema)
        try:
            db.execute("SET search_path TO " + schema)
            db.execute((ROOT / "db/schema.sql").read_text(encoding="utf-8"))
            scoped = psycopg.conninfo.make_conninfo(dsn, options="-c search_path=" + schema)
            app = create_app(
                scoped,
                Fernet.generate_key().decode(),
                True,
                httpx.MockTransport(route),
                web_key="",
            )
            passed = 0
            day = date(2026, 12, 22)
            with (
                TestClient(app) as http,
                patch("backend.slots.today", return_value=day),
            ):
                url = "/api/eval/conversations"
                for awb, case in cases.items():
                    start = (
                        http.post(url, json={"awb": awb, "tms_api_key": "offline-test"})
                        .raise_for_status()
                        .json()
                    )
                    chat = start["conversation_id"]
                    for turn in case["customer_turns"]:
                        http.post(
                            f"{url}/{chat}/messages", json={"text": turn}
                        ).raise_for_status()
                    actual = sandbox.shipments[awb].get("next_attempt", {})
                    gold = case["gold"]
                    if (
                        actual.get("slot") == gold["slot"]
                        and (date.fromisoformat(actual["date"]) - day).days
                        == gold["day_offset"]
                        and sandbox.writes[awb] == 1
                    ):
                        passed += 1
                    else:
                        print("Mismatch", awb, case["language"])
            print(f"Re-attempt date, slot and one write: {passed}/{len(cases)}")
            if passed != len(cases) or passed == 0:
                raise SystemExit(1)
        finally:
            db.execute("ROLLBACK")
            db.execute("DROP SCHEMA " + schema + " CASCADE")


if __name__ == "__main__":
    replay(Path(sys.argv[1]))
