"""Single-process rate limiter, authenticated reads and an isolated local TMS."""

from collections import defaultdict, deque
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from random import uniform
from threading import Lock
from time import monotonic, sleep
from uuid import uuid4

import httpx


def _retry_after_seconds(header):
    """Parse Retry-After as seconds (int/float) or HTTP-date, capped at 60s."""
    if not header:
        return 1.0
    value = str(header).strip()
    try:
        delay = float(value)
    except ValueError:
        try:
            target = parsedate_to_datetime(value)
            if target.tzinfo is None:
                target = target.replace(tzinfo=timezone.utc)
            delay = (target - datetime.now(timezone.utc)).total_seconds()
        except (TypeError, ValueError, OverflowError):
            return None
    if delay > 60:
        return None
    return max(1.0, delay)


class TransportClient:
    """Inject the transport for tests. Retry writes only through reconciliation."""

    _windows = defaultdict(deque)
    _lock = Lock()

    def __init__(self, key, tenant, transport=None):
        self.bucket = tenant.split("-", 1)[-1]
        self.client = httpx.Client(
            base_url="https://d2fx6o52qv8n2b.cloudfront.net",
            transport=transport,
            headers={"Authorization": "Bearer " + key},
            timeout=12,
        )
        self.limited = transport is None

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.client.close()

    def _limit(self):
        while self.limited:
            with self._lock:
                window = self._windows[self.bucket]
                now = monotonic()
                while window and now - window[0] >= 60:
                    window.popleft()
                if len(window) < 30:
                    window.append(now)
                    return
                delay = 60 - (now - window[0])
            sleep(max(delay, 0.01))

    def _send(self, method, path, **kwargs):
        max_attempts = 4 if method == "GET" else 3
        for attempt in range(max_attempts):
            self._limit()
            try:
                response = self.client.request(method, path, **kwargs)
            except httpx.TransportError:
                if method != "GET" or attempt == max_attempts - 1:
                    raise
                sleep(0.3 * 2**attempt + uniform(0, 0.15))
                continue
            if attempt == max_attempts - 1:
                return response
            if response.status_code == 429:
                wait = _retry_after_seconds(response.headers.get("Retry-After"))
                if wait is None:
                    return response
                sleep(wait)
            elif method == "GET" and response.status_code >= 500:
                sleep(0.3 * 2**attempt + uniform(0, 0.15))
            else:
                return response

    def get(self, path, **kwargs):
        return self._send("GET", path, **kwargs)

    def post(self, path, **kwargs):
        return self._send("POST", path, **kwargs)


class DemoTMS:
    """Local test data only. Each new case gets its own stable shipment ID."""

    def __init__(self):
        self.rows = {}
        self.lock = Lock()

    def create(self, lose_reply=False, reason="CUSTOMER_NOT_REACHABLE", language="en"):
        awb = "DEMO-" + uuid4().hex[:10].upper()
        at = datetime.now(timezone.utc).isoformat()
        self.rows[awb] = {
            "ndr": dict(
                awb=awb,
                ndr_id="N-" + awb,
                reason_code=reason,
                brand="Demo",
                attempted_at=at,
                customer={"phone": awb, "preferred_language": language},
            ),
            "shipment": dict(
                awb=awb,
                status="NDR",
                address={"city": "Mumbai"},
                payment_mode="COD",
                opted_out=False,
                next_attempt=None,
                timeline=[{"event": "DELIVERY_FAILED", "at": at}],
            ),
            "receipts": {},
            "drop": lose_reply,
        }
        return awb

    def respond(self, request):
        import json

        with self.lock:
            if request.url.path == "/v1/ndr":
                row = self.rows.get(request.url.params.get("awb"))
                return httpx.Response(200, json={"data": [row["ndr"]] if row else []})
            parts = request.url.path.split("/")
            if parts[2] == "pincodes":
                return httpx.Response(
                    200,
                    json=dict(
                        pincode=parts[3],
                        valid=len(parts[3]) == 6,
                        serviceable=parts[3] not in ("000000", "999999"),
                    ),
                )
            row = self.rows.get(parts[3])
            if not row:
                return httpx.Response(404)
            shipment = row["shipment"]
            if request.method == "GET":
                return httpx.Response(200, json=shipment)
            key = request.headers["Idempotency-Key"]
            if key not in row["receipts"]:
                if parts[-1] == "rto":
                    shipment.update(status="RTO_CONFIRMED")
                elif parts[-1] == "payment-mode":
                    shipment.update(
                        payment_mode="PREPAID_PENDING",
                        payment_link="https://example.invalid/demo-payment",
                    )
                elif parts[-1] == "address":
                    shipment.update(address=json.loads(request.content))
                elif parts[-1] == "opt-out":
                    shipment["opted_out"] = True
                elif parts[-1] == "reattempt":
                    choice = json.loads(request.content)
                    shipment.update(
                        status="REATTEMPT_SCHEDULED",
                        next_attempt={k: choice[k] for k in ("date", "slot")},
                    )
                    shipment["timeline"].append({"event": "REATTEMPT_SCHEDULED"})
                else:
                    return httpx.Response(404)
                row["receipts"][key] = dict(shipment)
                if row["drop"]:
                    row["drop"] = False
                    raise httpx.ReadTimeout("Simulated lost response", request=request)
            return httpx.Response(200, json=row["receipts"][key])
