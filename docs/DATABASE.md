# Dellivery NDR Rescue | PostgreSQL design

The TMS owns shipment status. PostgreSQL stores failed attempts, chat history and recovery work. An AWB can have several failures. Each failure can have at most one chat.

## Entity relationships

```mermaid
erDiagram
    tenants ||--o{ brand_config : "configures"
    ndr_events ||--o{ actions : "requires"
    actions |o--o{ actions : "can replace"
    tenants ||--o{ ndr_events : "receives"
    tenants ||--o{ opt_outs : "records"
    ndr_events ||--o| conversations : "may open"
    conversations ||--o{ messages : "contains"
    conversations |o--o{ actions : "tracks"
    conversations ||--o| reminders : "may schedule"
    ndr_events ||--o{ timeline_events : "has"
    conversations |o--o{ timeline_events : "may link to"
```

| Parent | Child | Parents per child | Children per parent | Child columns → parent columns if different |
|---|---|---|---|---|
| `tenants` | `brand_config` | 1 | 0..* | `tenant_id` |
| `ndr_events` | `actions` | 1 | 0..* | `tenant_id, ndr_id, awb` |
| `actions` | `actions` | 0..1 | 0..* | `replaces_action_id → id` |
| `tenants` | `ndr_events` | 1 | 0..* | `tenant_id` |
| `tenants` | `opt_outs` | 1 | 0..* | `tenant_id` |
| `ndr_events` | `conversations` | 1 | 0..1 | `tenant_id, ndr_id, awb` |
| `conversations` | `messages` | 1 | 0..* | `conversation_id → id` |
| `conversations` | `actions` | 0..1 | 0..* | `tenant_id, ndr_id, awb, conversation_id → tenant_id, ndr_id, awb, id` |
| `conversations` | `reminders` | 1 | 0..1 | `conversation_id → id` |
| `ndr_events` | `timeline_events` | 1 | 0..* | `tenant_id, ndr_id, awb` |
| `conversations` | `timeline_events` | 0..1 | 0..* | `tenant_id, ndr_id, awb, conversation_id → tenant_id, ndr_id, awb, id` |

## Tables and columns

PK means primary key, FK means foreign key and UQ means unique. Multiple PK columns form one composite key. Grouped foreign keys appear in the relationship table. A dash means there is no explicit default.

### 1. `tenants`

One TMS workspace and its encrypted credential.

| Column | PostgreSQL type | Key | Nullable | Default or generation |
|---|---|---|---|---|
| `tenant_id` | `text` | PK | No | — |
| `tms_key_ciphertext` | `bytea` | — | No | — |
| `created_at` | `timestamptz` | — | No | `now()` |

The application encrypts the TMS key before storage and keeps the decryption key outside PostgreSQL. The database checks for nonempty bytes. It cannot verify encryption.

### 2. `ndr_events`

One failed delivery attempt from the TMS.

| Column | PostgreSQL type | Key | Nullable | Default or generation |
|---|---|---|---|---|
| `tenant_id` | `text` | PK/FK | No | — |
| `ndr_id` | `text` | PK | No | — |
| `awb` | `text` | — | No | — |
| `brand` | `text` | — | Yes | — |
| `phone_hash` | `text` | — | No | — |
| `reason_code` | `text` | — | No | — |
| `attempted_at` | `timestamptz` | — | No | — |
| `received_at` | `timestamptz` | — | No | `clock_timestamp()` |

The pair (tenant_id, ndr_id) deduplicates incoming events. The AWB identifies the shipment and can repeat across attempts. The unique triple (tenant_id, ndr_id, awb) supports the child foreign keys.

### 3. `opt_outs`

One STOP record per tenant and customer.

| Column | PostgreSQL type | Key | Nullable | Default or generation |
|---|---|---|---|---|
| `tenant_id` | `text` | PK/FK | No | — |
| `phone_hash` | `text` | PK | No | — |
| `stopped_at` | `timestamptz` | — | No | `clock_timestamp()` |

STOP immediately suppresses matching contacts in this tenant. PostgreSQL queues one opt-out per distinct AWB, even without a conversation. A later NDR for the same contact also queues work. The worker must deliver each request to the TMS.

### 4. `conversations`

At most one chat for a failed attempt.

| Column | PostgreSQL type | Key | Nullable | Default or generation |
|---|---|---|---|---|
| `id` | `uuid` | PK | No | `gen_random_uuid()` |
| `tenant_id` | `text` | FK | No | — |
| `ndr_id` | `text` | FK | No | — |
| `awb` | `text` | FK | No | — |
| `handled_by` | `text` | — | No | `'bot'` |
| `version` | `bigint` | — | No | `0` |
| `address_draft` | `bytea` | — | Yes | — |
| `first_reply_at` | `timestamptz` | — | Yes | — |
| `outcome` | `text` | — | Yes | — |
| `language` | `text` | — | Yes | — |
| `state` | `text` | — | No | `'open'` |
| `created_at` | `timestamptz` | — | No | `now()` |
| `resolved_at` | `timestamptz` | — | Yes | — |

The pair (tenant_id, ndr_id) is unique. Owners are bot or human. Languages are en, hi, hinglish and ta. States are open, awaiting_confirmation, processing, resolved, closed and opted_out. Only resolved rows have resolved_at. Each update increments version. The encrypted address draft retains partial corrections between replies.

### 5. `messages`

One chat message from a customer, AI or operator.

| Column | PostgreSQL type | Key | Nullable | Default or generation |
|---|---|---|---|---|
| `id` | `bigint` | PK | No | `identity` |
| `conversation_id` | `uuid` | FK | No | — |
| `external_id` | `text` | — | Yes | — |
| `sender` | `text` | — | No | — |
| `body` | `text` | — | No | — |
| `reply_language` | `text` | — | Yes | Explicit preference or auto on a language-only turn |
| `is_reminder` | `boolean` | — | No | `false` |
| `sent_at` | `timestamptz` | — | No | `clock_timestamp()` |

Use sender customer, ai or ops. The pair of conversation ID and external ID ignores redelivery when an ID is supplied and the insert uses ON CONFLICT DO NOTHING. A browser should reuse its ID on retries. A new “yes” can have a different ID, so the booking guard still matters.

### 6. `actions`

One proposed or confirmed change to a shipment.

| Column | PostgreSQL type | Key | Nullable | Default or generation |
|---|---|---|---|---|
| `id` | `uuid` | PK | No | `gen_random_uuid()` |
| `tenant_id` | `text` | FK | No | — |
| `ndr_id` | `text` | FK | No | — |
| `awb` | `text` | FK | No | — |
| `conversation_id` | `uuid` | FK | Yes | — |
| `replaces_action_id` | `uuid` | FK | Yes | — |
| `idempotency_key` | `uuid` | UQ | No | `from id` |
| `last_error` | `text` | — | Yes | — |
| `kind` | `text` | — | No | — |
| `payload` | `jsonb` | — | No | — |
| `status` | `text` | — | No | `'proposed'` |
| `created_at` | `timestamptz` | — | No | `now()` |
| `confirmed_at` | `timestamptz` | — | Yes | — |
| `completed_at` | `timestamptz` | — | Yes | — |
| `retry_count` | `integer` | — | No | `0` |
| `next_retry_at` | `timestamptz` | — | Yes | — |

Every action references an NDR. Only opt_out can omit a chat. A proposed, pending, uncertain or successful action blocks another independent request of that kind for the same NDR. An active or successful reattempt blocks a return (RTO) and vice versa. Escalate a reversal to a human. A new slot or address must reference the last success of its kind, change the requested details and get fresh confirmation. Reuse the action UUID on retries.

### 7. `reminders`

One no-reply timer per conversation.

| Column | PostgreSQL type | Key | Nullable | Default or generation |
|---|---|---|---|---|
| `conversation_id` | `uuid` | PK/FK | No | — |
| `due_at` | `timestamptz` | — | No | — |
| `sent_at` | `timestamptz` | — | Yes | — |
| `cancelled_at` | `timestamptz` | — | Yes | — |
| `handoff_due_at` | `timestamptz` | — | Yes | — |

The conversation ID is both primary and foreign key. A reminder cannot be both sent and cancelled. A handoff deadline requires a sent reminder and must come after it. The worker checks for continued silence before handing over.

### 8. `timeline_events`

One event in the shipment’s operational history.

| Column | PostgreSQL type | Key | Nullable | Default or generation |
|---|---|---|---|---|
| `id` | `bigint` | PK | No | `identity` |
| `tenant_id` | `text` | FK | No | — |
| `awb` | `text` | FK | No | — |
| `ndr_id` | `text` | FK | No | — |
| `conversation_id` | `uuid` | FK | Yes | — |
| `event_type` | `text` | — | No | — |
| `actor` | `text` | — | No | — |
| `occurred_at` | `timestamptz` | — | No | `clock_timestamp()` |
| `details` | `jsonb` | — | No | `'{}'` |

Events can precede a chat. The schema reserves llm_usage fields for future per-call billing. The dashboard currently uses the supplied total pilot cost in INR. A delivery_confirmed event must come from actor tms. Record the verified delivery time from the shipment timeline.

### Customer invitations

Migration 005 adds `customer_invitations`. Each primary key `conversation_id` references one chat. The `encrypted_ticket` field holds an encrypted copy of the seven-day customer credential. Staff access requires a separate session. Invitation storage changes independently of the shipment version.

### 9. `brand_config`

Optional brand preferences within a tenant.

| Column | PostgreSQL type | Key | Nullable | Default or generation |
|---|---|---|---|---|
| `tenant_id` | `text` | PK/FK | No | — |
| `brand` | `text` | PK | No | — |
| `tone` | `text` | — | No | `'polite'` |
| `languages` | `text[]` | — | No | `ARRAY['en','hi','hinglish','ta']` |
| `allowed_actions` | `text[]` | — | No | `ARRAY['reattempt','address','prepaid','rto']` |

The service loads settings by tenant and brand. The tone controls the greeting. Unsupported languages and actions go to staff. STOP always applies.

## Views

These are saved queries over the nine tables.

- **`conversation_context`** Joins each chat to its failure and current proposal. The proposed action’s payload appears as pending_outcome, so there is one copy of the requested change.
- **`reminders_ready`** Lists due, unsent, uncancelled timers for open bot chats. Excludes suppressed contacts, prior customer replies and prior reminders.
- **`rescued_shipments`** Counts an AWB once in a tenant when a verified recovery precedes a TMS delivery. The delivery event mapping still needs a real sandbox example.
- **`shipment_timeline`** Combines intake, chat messages and operational events. Filter by tenant_id and awb, then order by occurred_at, entry_type and entry_id.

## Booking example

1. Record the NDR, check for an opt-out and open the chat once.
2. Save each exchange as a message. Store the proposed date and slot in `actions.payload`.
3. If the customer corrects the slot, cancel the old proposal and insert a new one. Confirm only the current proposal. After success a changed slot or address needs a new proposal linked by `replaces_action_id` and fresh confirmation.
4. Commit the pending action before the HTTP request. Send its generated UUID as `Idempotency-Key`.
5. After a timeout, mark the action uncertain and check the TMS shipment. Reuse the original key and payload on any retry. Never report an unverified booking as successful.
6. Write the verified event and chat reply. Count a rescue only after a verified recovery action and a later confirmed delivery.

The application must scope reads by tenant, mask personal information in prompts and logs, schedule due work and perform TMS calls. See [schema.sql](../db/schema.sql) for the executable definitions.
