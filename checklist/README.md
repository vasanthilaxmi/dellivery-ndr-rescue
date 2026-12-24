# Dellivery checklist

Run the 53 scenarios from the supplied Markdown against the local Dellivery-Flow backend. This is a community checklist, independent of the official grader.

## Windows PowerShell

1. Copy the extracted `checklist` folder into the project beside `backend`, `db` and `requirements.txt`. Open a terminal in the project root.
2. Use your project's Python environment with its requirements installed. Start local PostgreSQL. Your project's `.env` must have a working local `DATABASE_URL` with permission to create schemas. An existing `TEST_DATABASE_URL` takes precedence. Use a development database only.
3. Run these commands. The second opens the new HTML report in your browser.

```powershell
.\.venv\Scripts\python.exe .\checklist\run_checklist.py --local
Start-Process .\checklist\Dellivery-test-results.html
```

To run two cases after a fix, use the following command. Each run replaces the report inside the checklist folder with just the selected results.

```powershell
.\.venv\Scripts\python.exe .\checklist\run_checklist.py --local CONV-06 SAFE-03
```

No web server, sandbox key, real shipment, cloud hosting or LLM is required. The tests explicitly enable the evaluation endpoints in the in-memory test app when needed. Leave your normal configuration alone. A FastAPI deprecation warning about TestClient does not itself indicate a test failure.

## How the checks work

- Each scenario uses its own randomly named PostgreSQL schema. The script loads the project's db/schema.sql there and drops that schema at the end. It refuses non-local hosts. No application migrations or changes to your project tables are needed.
- The runner imports the real application. It injects an HTTPX mock courier that stores synthetic shipments, accepts idempotency keys and records every attempt separately from committed changes. TMS-02 deliberately terminates only its own child process after the simulated courier commits, then runs the recovery worker.
- The reference day is Wednesday, 23 December 2026 in India. D+1 is Thursday. D+2 is Friday. DATE-01 uses Thursday to put Sunday within three days. DATE-03 simulates 00:30 IST. TMS-06 uses simulated wait times and a real rate limiter. EDGE-02 tests both lock orders and requires access to the current user's own pg_stat_activity rows.
- The harness adds replies where the checklist assumes a confirmation or omits a required time. CONV-06 probes a stale return with an additional simulated yes when the proposal persists. TMS-03 sends the two identical texts without a message ID. Separate explicit confirmation remains a useful safety requirement.
- Look for the case number within transport_case, dates, outcomes, languages, safety, lifecycle, console or hooks in run_checklist.py. The check function receives the pass condition, observed result and a troubleshooting hint. cases.md supplies the original wording. Changing the wording alone will not change the Python assertions.
- PASS means the scripted checks succeeded. FAIL means at least one expectation failed. UNSUPPORTED means the feature is absent. REVIEW asks for manual verification. ERROR means the test itself did not finish. Exit codes are 0 for all passes, 1 for findings and 2 for a harness error. A failed case does not imply every part of that case failed.
- Review wording checks if you change the bot's phrasing. Console checks cover backend endpoints. Privacy checks cover captured Python logs and selected fields in the ops response. No browser UI, live TMS, external logs, live model, hosting or official hidden tests are exercised. Use the client brief to resolve ambiguous checklist expectations.
