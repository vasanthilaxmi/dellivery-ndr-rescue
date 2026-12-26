# Dellivery NDR Rescue architecture

The courier system owns the shipment. Our database owns the conversation and the record of what the customer authorized. An AWB identifies a shipment. An NDR ID identifies one failed attempt.

```mermaid
flowchart TD
  Chat["Vue customer chat"] --> API["FastAPI"]
  Hooks["Evaluation hooks"] --> API
  Desk["Vue staff desk"] --> API
  API --> Rules["Language and confirmation rules"]
  Rules --> Filter["Filter eligible text"]
  Filter --> Model["Optional Groq interpretation"]
  Model --> Rules
  Rules --> DB[("PostgreSQL")]
  Jobs["Timers and retries"] --> DB
  DB --> Dispatch["Confirmed action"]
  Dispatch --> TMS["HTTPX courier client"]
  TMS --> Verify["Verify courier state"]
  Verify --> DB
```

## Trace a booking in the code

1. In `backend/main.py`, `start` reads the NDR and shipment. A repeated intake uses the unique tenant and NDR pair. The browser demo uses a simulated courier. The test hooks and configured desk use separate namespaces to prevent cross-access.
2. In `backend/slots.py`, the local parser interprets relative dates in India time, weekdays, ISO dates and month names. A request must identify one date and one slot, from today to three days ahead, excluding Sunday. Ambiguous or negative messages trigger clarification. Short confirmations retain the chat language.
3. In `respond`, the assistant proposes a slot, corrected address, prepaid switch or return. It repeats the proposed change. For an address, `backend/address.py` checks the six-digit PIN against the courier's valid and serviceable flags. When a new partial address lacks a landmark, ask for missing fields without silently assuming the original city. A correction missing only the city shows the existing city for confirmation. Complex free-form addresses may require staff review.
4. In `turn`, one conditional update changes the current proposed action to pending. The browser sends the displayed proposal ID. Each browser turn has a separate message ID. The transaction commits before HTTP. STOP is checked before bot ownership, including during takeover.
5. In `backend/recovery.py`, `dispatch` sends the stored action UUID as the idempotency key. Success requires the same AWB and matching courier fields. After a timeout it reads the shipment first. Retrying reuses the exact key and payload. The verified event, resolution and reply commit together.
6. In `backend/jobs.py`, the scheduler reclaims unfinished actions using a short lease and PostgreSQL row locking. Increasing retry delays are capped. Repeatedly unverified writes transfer to staff with an uncertainty notice. Staff must check the courier record before making an external change. Opt-out retries continue. One reminder is eligible only before the first reply. Continued silence transfers the case without a second reminder.
7. In `frontend/src.js`, the desk and customer chat poll FastAPI every four seconds. A customer invitation contains a time-limited credential in a URL fragment. The server stores one encrypted ticket per conversation in customer_invitations and locks the chat before reissue. A signed-in staff session is denied access to customer conversation endpoints. The browser sends it as a header. The staff list and details use separate authenticated routes in `backend/ops.py`.

## Database responsibilities

| Relation | Why it exists |
|---|---|
| `tenants` | Persist encrypted credentials for retries. Keep the encryption key outside PostgreSQL. |
| `ndr_events` | Deduplicate failures and match a normalized phone using a tenant-specific keyed fingerprint. |
| `conversations` | Track the owner, language, timestamps, version, outcome and encrypted address draft. |
| `messages` | Preserve ordered customer, bot and staff turns. One reminder and at most one row for each supplied external message ID. |
| `actions` | Store immutable requests, confirmation, retry times, idempotency key and status. |
| `opt_outs` | Suppress every contact match within the tenant. Queue per-AWB writes even without a chat. |
| `reminders` | Record the initial deadline, cancellation, send time and handoff deadline. |
| `timeline_events` | Store shipment events. The timeline view joins intake, chat turns and operational events. |
| `brand_config` | Scope greeting tone, supported languages and allowed actions by tenant and brand. Opt-out always takes priority. |

An active or successful return excludes a re-attempt and vice versa. A second “yes” cannot create another booking. A new address after a successful address update must change the details and reference the prior action. The chat requires fresh confirmation. Post-booking reversals go to staff. A compatible change such as switching COD to prepaid has its own confirmation. The last successful booking remains available independently of the latest action.

## Operational boundaries

- Run one Uvicorn worker. Throttling and simulator records are process-local. The database persists chat and jobs. An interrupted simulated shipment may require a new demo case. Real retries recover the key from PostgreSQL.
- The Render configuration enables `POLL_TMS` when a TMS key is provided. The local default is off. The poller follows the open feed's next page and skips existing events. With a backlog of 2,000, the initial scan and shipment reads can take over an hour under the shared quota. The 30-minute outreach target requires prioritizing fresh events or a webhook in a live rollout.
- When enabled, the external Groq API receives filtered input, a limited set of delivery fields and, for some reads, verified facts for follow-up questions. Python enforces authorization and validates writes. A local fallback handles timeouts and quota limits. The staff view masks recognized phone numbers, address submissions and links. Regex-based detection can miss unusual text. Private customer history and courier requests contain sensitive fields. Production use requires a retention policy, individual staff accounts and audit controls.
- The desk counts chats with an outgoing message as contacted and verified actions as resolved. The median measures time from the failed attempt to verified resolution. Rescue percentage requires a later verified delivery per distinct AWB. The example assumes a dated `DELIVERED` event and matching status. No delivered sandbox example has confirmed this mapping. Until there is evidence the desk shows Pending. Cost per rescue uses the operator-supplied pilot total for the desk tenant and the same verified count. Payment-link creation is never counted as payment completion.
- A sleeping server cannot keep timers punctual. Jobs resume on wake. The client checks for payment links from the TMS. Sandbox links are illustrative. There is no payment processor, WhatsApp gateway, outbound calling or automated customer-link distribution.
