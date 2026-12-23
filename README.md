# Dellivery NDR Rescue

A Vue 3 chat and staff desk for failed shipments. FastAPI interprets customer messages, PostgreSQL stores each decision and HTTPX applies confirmed changes to the Dellivery sandbox. The local simulator needs no courier key or paid model. The agent uses explicit language rules and templates.

## Start on Windows

Use Python 3.12 and PostgreSQL 14 or newer. Extract the project and open its folder in VS Code. From PowerShell run the following commands one at a time.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m backend.setup
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8000 --no-access-log
```

Open [the desk](http://127.0.0.1:8000). Sign in with the value of `OPS_PASSWORD` in your private `.env` file, excluding quotes. A new database has no cases yet. Choose a reason and language and click **New case**. The Vue bundle is included.

**Upgrading from the first Dellivery-Flow ZIP**. Stop the old server. Back up the database and keep the existing `.env` in the project root. Replace the project files and run the last three commands above. Setup adds the encrypted address draft column, leaves existing rows in place and generates a staff password if absent. Keep your original `APP_SECRET`. Simulated TMS shipments live in memory, so create a new simulator case after restarting.

Setup uses PostgreSQL on 127.0.0.1 port 5432 and asks for a database login with permission to create the local database `ndr_flow`. If you already have an empty database, supply `DATABASE_URL` in `.env` before setup. If setup fails, fix the error before running Uvicorn. A server can display HTML even when PostgreSQL is unavailable. Only databases that predate the decision index need `db/migrations/002_decisions.sql`.

## Try the main flows

| Choose | Send or click | Expected result |
|---|---|---|
| Unreachable | Test lost response → Evening → Yes, confirm → Send “Yes” again | One verified booking after a dropped reply. |
| Later delivery | Enter a permitted weekday and slot, then “ok” | The exact date and slot appear before confirmation. Sunday is excluded. |
| Wrong address | “Flat 12, Lake Road, near Test Park, Mumbai, 40001” then “400013” then “theek hai” | The first PIN fails. The corrected address needs confirmation before saving. |
| Cash unavailable | “Send me a UPI link” then “yes” | A test payment link. No money is collected. |
| Refused | “Return it” then “yes” | The courier records a confirmed return. |
| Any | “operator” or Review as staff → Take over | A handover notice, staff replies and no further bot responses. |
| Any, including takeover | STOP | Local contact suppression and a courier opt-out for each known matching shipment. |

For a two-browser test, use **Create customer link**. Open that private link in an incognito window. On the desk, open the case and choose **Take over**. Type a reply in the staff view. The other browser refreshes about every four seconds. The link is a credential for one chat and expires after seven days. Staff sessions last eight hours. Do not publish links or passwords.

For a quick reminder demo set `REMINDER_SECONDS=15` and `HANDOFF_SECONDS=30` in .env and restart. Open a new case and leave it unanswered. The scheduler checks every ten seconds. Expect one reminder, followed by silent handover if there is still no reply.

## Sandbox and evaluation

Set `TMS_API_KEY` privately on the server and restart to switch the staff desk to a sandbox tenant. Enter an open AWB. Confirmations change that test shipment. Optional `POLL_TMS=true` scans the open feed across pages. It uses the same 30 requests per minute budget as chat. Leave polling off during a focused demo. New cases are recorded in web chat. Distributing the private chat link to a real customer is outside this demo.

Set `ENABLE_EVAL=true` to enable both POST hooks. Each test supplies its own key. The web key is never substituted. With the flag off the two routes are absent.

| Route | JSON |
|---|---|
| `/api/eval/conversations` | `{"awb":"<AWB>","tms_api_key":"<test key>"}` |
| `/api/eval/conversations/{id}/messages` | `{"text":"Tomorrow evening"}` then `{"text":"Yes"}` |

## Reproduce the checks

Use a disposable PostgreSQL database with schema creation permission. Provide the original pilot ZIP separately. Customer data and secrets are excluded from this repository.

```powershell
$env:TEST_DATABASE_URL = 'postgresql://user:password@localhost:5432/ndr_test'
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\.venv\Scripts\python.exe -m tests.replay "C:\path\to\dellivery_pack_v1.1.zip"
```

The known pilot conversations were used in development. The replay checks outcome categories against a simulated TMS on 22 December 2026 IST. It checks the slot and day, address fields, rejected PINs and single writes. Silence is tested with a forced timer. Conversational cases check events and reply presence. STOP is scored on suppression and the write. The pilot uses the stricter silence policy after STOP. This is a regression score, not an estimate of hidden-test accuracy.

The included tests also cover competing decisions, duplicate messages, expiry and confirmation logic, lost replies, retry escalation, tenant access, reminders and staff takeover. See [verification details](docs/verification.md).

## Read the code

Start with [architecture](ARCHITECTURE.md), [database field guide](docs/DATABASE.md), [diagram](output/pdf/Dellivery-ERD.pdf), [discovery](docs/discovery.md) and [manual deployment](docs/deploy.md). To rebuild the frontend, run `npm ci` then `npm run build` inside `frontend`. Edit `src.js` and `index.html`. The bundled `app.js` is generated.

Use synthetic sandbox data only. Raw chat messages and confirmed action payloads remain in the private database. The staff view masks recognized sensitive details. No external language model receives customer text. No public deployment is included.
