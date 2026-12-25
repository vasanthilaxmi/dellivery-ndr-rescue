# Verification record

These checks used disposable shipments and synthetic contact data. No credentials are included.

## Automated checks

- The original PostgreSQL and FastAPI suite has 24 tests. Additional checks cover contact suppression, language preferences, delivery windows, brand permissions and rescue costs. Cases include simultaneous Yes messages, an invalidated proposal, dropped TMS responses, worker recovery, escalation, PIN corrections, tenant isolation, one reminder, takeover and STOP.
- The 300 supplied transcripts were replayed on a simulated courier with the clock fixed to 22 December 2026 IST. The parser was tuned on these examples. Hidden conversations remain untested.
- The desktop and 390-pixel browser checks exercised staff login, a lost reply, a repeated confirmation, separate customer access, staff takeover, automatic refresh, STOP, and Hindi quick replies.

| Expected outcome | Matched / supplied |
|---|---:|
| Re-attempt | 97 / 97 |
| Address update | 55 / 55 |
| Prepaid | 31 / 31 |
| Return | 26 / 26 |
| One reminder | 21 / 21 |
| Polite close | 20 / 20 |
| Redirect | 18 / 18 |
| No compensation promise | 17 / 17 |
| Opt-out | 15 / 15 |

## Sandbox evidence

On 23 December the evaluation routes used a separate sandbox tenant for four shipments. After a second confirmation each shipment history contained DELIVERY_FAILED and exactly one expected event. The four events were ADDRESS_UPDATED, PAYMENT_LINK_SENT, RTO_CONFIRMED and REATTEMPT_SCHEDULED. The payment mode was PREPAID_PENDING. No money changed hands.

On 22 December a separate live test deliberately discarded the response to a successful re-attempt. Reading the shipment verified the correct date and slot. Another Yes caused no duplicate booking. A closed NDR was still scheduled, with no evidence of delivery. Rescue rate and cost per delivered rescue therefore remain unverified.
