# Dellivery NDR Rescue

A Vue 3 chat and staff desk for failed shipments. FastAPI interprets customer messages, PostgreSQL stores each decision and HTTPX applies confirmed changes to the Dellivery sandbox. The local simulator needs no courier key or paid model. The assistant combines local validation and templates with optional Groq interpretation and follow-up questions.

## Start on Windows

Use Python 3.12 and PostgreSQL 14 or newer. Extract the project and open its folder in VS Code. From PowerShell run the following commands one at a time.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m backend.setup
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8000 --no-access-log
```

Open [the desk](http://127.0.0.1:8000). Sign in with the value of `OPS_PASSWORD` in your private `.env` file, excluding quotes. A new database has no cases yet. Choose a reason and language and click **New case**. The Vue bundle is included.

**Upgrading from the first Dellivery-Flow ZIP**. Stop the old server. Back up the database and keep the existing `.env` in the project root. Install the changes and run the last three commands above. Setup adds the invitation table, address draft and reply language columns, leaves existing rows in place and generates a staff password if absent. Keep your original `APP_SECRET`. Simulated TMS shipments live in memory, so create a new simulator case after restarting.

Setup uses PostgreSQL on 127.0.0.1 port 5432 and asks for a database login with permission to create the local database `ndr_flow`. If you already have an empty database, supply `DATABASE_URL` in `.env` before setup. If setup fails, fix the error before running Uvicorn. A server can display HTML even when PostgreSQL is unavailable. Only databases that predate the decision index need `db/migrations/002_decisions.sql`.

## Language, privacy and external AI

The initial greeting follows the failed delivery record or the demo settings. Customers can pick English, Hindi, Hinglish, Tamil or Auto, or send a standalone preference such as “I want in English”. A preference changes subsequent bot replies without confirming a shipment action.

Set `DELIVERY_AI=true` and `GROQ_API_KEY` privately to enable the direct Groq API. The local courier simulator and Groq are independent. Use `python -m backend.delivery_ai --live` to check a synthetic calendar question. To check informal wording use `python -m backend.delivery_ai --live-chat`. Each live check uses one or two Groq requests and never accesses the courier. For an offline check set `DELIVERY_AI=false`, use a disposable local test database and run `python verify_groq.py`.

Before calling Groq, the server replaces clearly delimited name introductions, Indian mobile numbers and emails with placeholders. It keeps suspected addresses, shipment identifiers and remaining digits local. Common chat shorthand can pass through, and unambiguous spelling variants can be normalized to delivery words. Unrecognized words are hidden. When too much is hidden, processing stays local. Address conversations use only fixed questions for supported lookups. Groq can receive the remaining words, language, initial failure reason, pending action type, relevant date or slot, the IST calendar and a verified fact for an optional follow-up. The application keeps courier keys and raw chat history local. Filtering is conservative but cannot guarantee that every name or unusual address is recognized. Use synthetic data only.

Groq interprets free-form requests and can suggest a question or request a scoped lookup. Python validates actions, confirmation, delivery limits and courier results. Ambiguous, unavailable or rate-limited model calls fall back to local handling. The default process limits are five calls per rolling minute and 85 per rolling day, configurable through `GROQ_CALLS_PER_MINUTE` and `GROQ_CALLS_PER_DAY`. A restart resets the counters. They do not enforce account billing limits.

To inspect routing locally, set `$env:DELIVERY_AI_TRACE = "true"` in PowerShell before starting Uvicorn. Log messages distinguish local handling, a filtered Groq request, a valid model response and fallback. They contain no message text, credentials or shipment IDs. The trace is off by default. A Groq response still passes through Python validation.

The chat accepts day-first dates (`DD-MM-YYYY` or `DD/MM/YYYY`) and ISO dates. When choosing a date for a given slot, a day number or ordinal refers to the current four-day calendar. Changing the date of a proposed booking requires a new confirmation. A place name in a partial address requires clarification before it can be used as a city or locality.

A stated time is a suggestion for a window in IST. The pilot assumes 06:00–11:59 for morning, 12:00–16:59 for afternoon and 17:00–21:59 for evening. The customer confirms the window. No exact time is promised. Explicit requests to stop contact suppress bot replies, staff replies and reminders.

## Brand policy and cost

Optional `brand_config` rows are scoped by tenant and brand. The first configured language is the initial fallback. Unsupported language requests and disallowed changes go to staff. A new action is checked again at confirmation. Existing confirmed requests keep their reconciliation logic. STOP always works. The tone controls the greeting only. Supported values are polite, friendly and formal.

The desk counts distinct shipments with a verified recovery and a later TMS delivery. Set `PILOT_COST_INR` to the actual cumulative operating cost for the same staff tenant and period, including any model, hosting and staff costs. The desk divides the supplied amount by verified rescues. Missing costs and zero rescues display Pending. There is no automated billing import. The delivered-event format still needs confirmation on a delivered sandbox shipment.

## Staff and customer sessions

Run `python -m backend.setup` once after updating. Migration 005 adds the invitation table without rewriting existing chat data. Keep the same `APP_SECRET` to read encrypted records. Create a fresh simulator shipment after a restart because courier data in local simulation lives in memory.

New cases open in the masked staff view. To play the customer during a demo, select **Create customer link**, then **Copy link** and paste it into a private browser window with no staff session. The ticket grants access to that one chat. Treat the link as confidential. A staff session cannot use customer routes even with a ticket. The link alone authenticates the separate browser. This demo does not verify who holds the link. Links generated before this upgrade remain valid until their original expiry.

Staff take over before sending replies. Staff text is stored with the staff sender and cannot approve a proposal or opt the customer out. Customer STOP blocks subsequent contact and reminders across the same contact in that tenant. The initial reminder is due after 30 minutes of silence, then handoff after another hour by default. The worker must be running. The first customer response cancels this initial timer.

A customer can provide a slot or date first. The pending question retains the supplied detail for 30 minutes. Selecting another action replaces the question. A compatible change after booking needs a fresh confirmation and courier validation. Returning a parcel that already has a verified re-attempt requires staff review. A payment link request is not proof of payment.

The desk masks address text, address confirmations, detected contact details and URLs. Most free-form replies in an address case are hidden. Short recognized requests can be summarized. An affirmative reply is not an action receipt. Check the timeline for courier verification.

## Try the main flows

| Choose | Send or click | Expected result |
|---|---|---|
| Unreachable | Test lost response → Evening → Yes, confirm → Send “Yes” again | One verified booking after a dropped reply. |
| Later delivery | Enter a permitted weekday and slot, then “ok” | The exact date and slot appear before confirmation. Sunday is excluded. |
| Wrong address | “Flat 12, Lake Road, near Test Park, Mumbai, 40001” then “400013” then “theek hai” | The first PIN fails. The corrected address needs confirmation before saving. |
| Cash unavailable | “Send me a UPI link” then “yes” | A test payment link. No money is collected. |
| Refused | “Return it” then “yes” | The courier records a confirmed return. |
| Any | “operator” or staff chooses Take over | A handover notice, staff replies and no further bot responses. |
| Any, including takeover | STOP | Local contact suppression and a courier opt-out for each known matching shipment. |

For a two-browser test, use **Create customer link**. Open that private link in an incognito window. On the desk, open the case and choose **Take over**. Type a reply in the staff view. The other browser refreshes about every four seconds. The link is a credential for one chat and expires seven days after issue. Reopening a case reuses the same valid ticket from encrypted storage. Staff sessions last eight hours. Do not publish links or passwords.

For a quick reminder demo set `REMINDER_SECONDS=15` and `HANDOFF_SECONDS=30` in .env and restart. Open a new case and leave it unanswered. The scheduler checks every ten seconds. Expect one reminder, followed by silent handover if there is still no reply.

## Sandbox and evaluation

Set `TMS_API_KEY` privately on the server and restart to switch the staff desk to a sandbox tenant. Enter an open AWB. Confirmations change that test shipment. The Render Blueprint enables `POLL_TMS=true`. With a staff sandbox key the worker scans all pages on startup and waits 60 seconds between scans. Local polling is opt-in. It uses the same 30 requests per minute budget as chat. Leave polling off during a focused demo. New cases are recorded in web chat. Distributing the private chat link to a real customer is outside this demo.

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

Start with [architecture](ARCHITECTURE.md), [database field guide](docs/DATABASE.md), [discovery](docs/discovery.md) and [manual deployment](docs/deploy.md). To rebuild the frontend, run `npm ci` then `npm run build` inside `frontend`. Edit `src.js` and `index.html`. The bundled `app.js` is generated.

Use synthetic sandbox data only. Raw chat messages and confirmed action payloads remain in the private database. The staff view masks recognized sensitive details. When enabled, Groq receives a filtered version of eligible messages and limited delivery context. Do not include secrets, personal data, or private links in examples or bug reports.
