# TMS notes: what the sandbox really does

Measured on 24 December 2026 with our own sandbox key. Items marked **[test]** are checked by `backend/tests/test_tms_contract.py`, which passes on both the real sandbox and our fake.

## Most important for us
1. **A new Idempotency-Key books again.** A second re-attempt replaces the slot, but adds a second `REATTEMPT_SCHEDULED` event. The TMS does not stop double booking; we must. **[test]**
2. **The same key is safe.** It returns the first answer and changes nothing, even if the data differs. **[test]**
3. **Keys are shared across shipments and actions.** Reusing one elsewhere returns 200 with the *other* shipment's data and writes nothing. Keys must be unique, and we must check `awb` in every response. **[test]**
4. **A repeated key returns the old answer, not the current state.** Read the shipment to verify the final result.
5. **Address and prepaid updates leave the NDR open.** The parcel still has no delivery slot. **[test]**
6. **RTO is not final.** The TMS accepts a re-attempt after RTO, so we must block that ourselves. **[test]**
7. **After opt-out, other writes fail** with 409 `OPTED_OUT`. Finish any confirmed write before sending the opt-out. **[test]**
8. **Every NDR made with `/v1/sandbox/ndr` has the same phone number.** Blocking by phone after one STOP would silence every other test shipment.

## Reading
- Pages hold 50 events at most, even if more are requested. **[test]** A full load is 40 pages.
- The last page has `next_page: null`. A page past the end is empty, not an error.
- New NDRs are added at the end of the list, so they appear on the last page.
- `?awb=` adds `status: open|closed`. An unknown shipment gives an empty list there, but 404 from `/v1/shipments/{awb}`.
- An address update changes the shipment, but the NDR keeps the old address.
- `/v1/sandbox/ndr` accepts any reason code, so the agent needs a flow for unknown reasons.

## Writing
- **Dates:** today to 3 days ahead in Indian time. Errors are `BAD_DATE`, `SUNDAY` and `BAD_SLOT`, all 422. **[test]**
- **Past slots today are accepted.** We booked "today, morning" late in the evening. We must block this ourselves.
- **Pincode:** `BAD_PINCODE` if not 6 digits, `NOT_SERVICEABLE` if not covered. A rejected write does not use up its key. **[test]**
- **City is not checked against the pincode.** Pune's pincode with "Delhi" was accepted.
- **`line1` needs at least 5 characters.** Shorter values such as "B-17" fail with a misleading "line1 is required", so ask for the street too. **[test]**
- **Prepaid** sets `PREPAID_PENDING` and returns a `payment_link` for the customer. It cannot be switched back to COD. **[test]**
- **RTO** works without a reason, but we will always send one.

## Limits and failures
- 30 requests per clock minute. The counter resets at :00, and `Retry-After` gives the seconds left.
- Two simultaneous writes with one key produced one re-attempt.
- Random 500s appeared on 2 of about 100 calls in the first probes, both on reads. One later 500 took 12 seconds to arrive, so requests need a timeout.

- `POST /v1/sandbox/ndr` and `POST /v1/sandbox/tenants` returned 500 every time on 26 December, while reads worked. Both worked again on 27 December. When creating fails, our demo uses an existing delivery.

## Webhook
Checked on the live app on 27 December 2026.
- `POST /v1/webhooks` with a `url` registers an address, and events for new NDRs then arrive there.
- Both test events contained a shipment number that our code found, and arrived within 0.1 seconds of the failure.

## Not known yet
- **Whether a failed write was still applied.** We saw no failed writes. The brief says the test TMS does this, so our fake can produce it.
- **How often webhooks are dropped.** We received 2 of 2 in the first live check, which is too few to judge.
