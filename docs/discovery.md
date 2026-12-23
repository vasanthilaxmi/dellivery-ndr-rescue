# Dellivery NDR Rescue | Pilot discovery

## Who needs what

About 18% of cash-on-delivery shipments fail on the first attempt. A 40-person desk in Gurugram calls customers from a spreadsheet and reaches about 35%, often after a courier has marked a return. Each return to origin (RTO) costs the brand ₹150–₹200.

Customers need a quick way to correct a failed delivery in their language. Desk staff need a timeline, an exception queue and immediate takeover. Couriers need one accurate instruction in the transport management system (TMS). Brand and operations leads need to know whether more parcels actually arrive.

## Pilot scope

Poll the NDR feed, deduplicate events and start a web chat within 30 minutes of failure. The pilot pack contains 2,000 distinct shipments across ten brands. The failure reason guides the opening question. The customer's reply determines the action.

| Failure | Cases | First action |
|---|---:|---|
| Unreachable | 757 | Ask when the customer can receive the order. |
| Address issue | 462 | Collect house number, street, landmark, city and pincode. Check serviceability before saving. |
| Future delivery requested | 270 | Confirm an exact date and slot in IST, today through three days ahead, excluding Sundays. |
| Customer refused | 266 | Clarify once. Record RTO on confirmed refusal or denial of the order. |
| Cash unavailable | 245 | Offer prepaid. The TMS sends the payment link. |

Confirm the proposed change before writing. Report success only after TMS verification. Support English, Hinglish, Hindi and Tamil. For the 613 shipments without a language preference, offer a language choice and adapt to the reply.

After silence, send one reminder and then hand off to the desk. Human takeover pauses automation. End abuse politely without changing shipment status. On STOP, suppress all outreach to that customer across the tenant, cancel reminders and record the opt-out in the TMS.

**Outside the pilot** are collecting payments, issuing refunds, offering discounts or free delivery, planning routes and replacing the courier app.

## Four-week scorecard

| Measure | Proposed definition | Target |
|---|---|---|
| First outreach | Eligible NDRs messaged within 30 minutes of the attempt / eligible NDRs | 100% |
| RTO rate | Returned shipments / shipments in the agreed pilot cohort | From 31% to below 24% |
| Re-attempt success | Successful deliveries on the next attempt / completed next attempts | Above 70% |
| Time to resolve | Median time from failed attempt to verified resolution, including desk resolutions | Under 2 hours |

Confirm the historical 31% denominator with operations before comparing cohorts. Track replies separately from outreach. Show pending cases and their age so slow cases remain visible.

**Rescued** means a shipment with an NDR, a verified recovery action and a later confirmed delivery. Count each shipment once. Report bookings separately. Rescue rate is rescued shipments divided by distinct eligible failed shipments in the same cohort. Show “pending” if delivery data is unavailable. Divide pilot operating cost by confirmed rescues when the count is positive. Investigate costs above ₹10 per rescue.

## Risks and week-one checks

- **Duplicate bookings.** Persist one idempotency key per confirmed action. Reuse it after a timeout, check the TMS timeline and escalate uncertain results. Respect 30 requests per minute per key and Retry-After.
- **Privacy and wrong actions.** Mask personal details before prompts and logs. Keep validation and write permissions in backend code. Audit incorrect bookings, duplicate writes and post-opt-out messages daily.
- **Rollout.** Replay the 300 labelled conversations before launch. In week one, compare outcomes by brand, language and failure reason against a similar manual cohort. Review missed contacts and escalations with the desk.

**Open decisions** include reminder timing and access to final delivery outcomes. The supplied events and chats alone cannot establish RTO reduction.

*Sources — Pilot pack v1.1, client brief, kickoff transcript, NDR events, sample conversations and supplied TMS API notes.*
