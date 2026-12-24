# Discovery note: NDR rescue pilot

**For:** Ritu Malhotra, Head of Last-Mile Operations, Dellivery. **Date:** 24 December 2026.
**Sources:** client brief, kick-off call, 2,000 sample failed deliveries and our own tests of the TMS sandbox.

## The problem
About 18% of cash-on-delivery (COD) shipments fail on the first attempt. Each failure is an NDR (non-delivery report). If nobody fixes it, the parcel is returned (RTO), which costs the brand ₹150 to ₹200.

The desk reaches only about 35% of these customers, and usually after the courier has marked the return. **We believe the main problem is late contact, not unwilling customers.** In the sample, only 13% of failures are refusals:

- **38%** customer not reachable
- **23%** address problem
- **14%** customer asked for a later delivery
- **13%** refused, or says they did not order
- **12%** no cash ready

## Users and what they need
- **Customers:** a quick fix in their own language, and no spam. In the sample, 31% have no recorded language.
- **NDR desk (Fatima, 40 people):** only the cases that need a person, with the full history.
- **Operations (Ritu):** every conversation, the number rescued and the cost of each rescue.
- **TMS team (Karan):** no overload and no double bookings.
- **Brands:** fewer returns, and no promises made in their name.
- **Legal:** no phone numbers or addresses in outside AI logs, and STOP respected permanently.

## Process
**Today:** delivery fails → spreadsheet → agent calls, often too late → most customers not reached → return.

**Pilot:** delivery fails → chat within 30 minutes → customer confirms a fix → TMS updated → courier sees it on the next run. If there is no reply, we send one reminder and then pass the case to the desk.

## How we measure success
Outcomes, over 4 weeks:

- **RTO rate:** returned ÷ shipments in the agreed base. From 31% to **below 24%**. Source: TMS.
- **Re-attempt success:** delivered ÷ re-attempts completed. **Above 70%**. Source: TMS.
- **Time to resolve:** median time from failed attempt to saved outcome. **Under 2 hours**.

Early signals, checked daily:

- **Contacted in time:** first message within 30 minutes ÷ all NDRs. Target **95%** (our proposal).
- **Rescued:** fix saved in the TMS ÷ customers contacted. No target until week 1 gives a baseline.
- **Cost per rescue:** all running costs ÷ rescued shipments. **₹10 or less**.
- **Safety:** double bookings, false promises and messages after STOP. Target **zero** for each.

"Rescued" means a fix is saved, not that the parcel was delivered. We report the two separately. To prove the effect, we suggest leaving a small random group on today's process and comparing the results.

**Value:** if the agreed base is 100 shipments, moving from 31% to 24% avoids 7 returns, worth ₹1,050 to ₹1,400 to the brand.

## Scope
**In the pilot**

- All five failure reasons, in English, Hindi, Hinglish and Tamil, on a WhatsApp-style web chat
- New slot, corrected address with pincode check, prepaid switch, confirmed return and opt-out
- TMS updates, a timeline per shipment, and a console with human takeover and metrics

**Not in the pilot, and why**

- **Real WhatsApp messages:** they need business approval; the web chat proves the workflow first.
- **Refunds, discounts or free delivery:** nobody is allowed to promise them.
- **Taking payments:** the TMS sends the payment link.
- **Changing a booked slot automatically:** the TMS records a second booking, so a person handles it.
- **Courier routing and calls to customers:** calls may follow once chat works reliably.

## Main risks
- **Double booking.** The TMS accepts a second booking if the request key changes. We allow one per NDR and check uncertain results.
- **Misunderstood customer.** We repeat the exact date or address and act only after a clear yes.
- **Private data reaching AI.** We mask it on our server, and typed addresses are never sent.
- **A false promise.** Customer messages come from approved wording, not free AI text.
- **TMS outage.** We save the request, retry safely, and never say "booked" before it is.
- **Fixed address, but no delivery.** An address or payment change does not book a slot, so we ask for one next.
- **Free AI and hosting limits.** They suit the demo only; a real launch needs paid capacity.

## Questions to settle before launch
1. **What is the 31% a share of?** It cannot be all COD shipments if only 18% fail the first attempt. We assume failed shipments. *Ritu*
2. **When is a parcel marked for return?** Half the sample is already on attempt 2, so this sets our real deadline. *Karan*
3. **What hours are morning, afternoon and evening, and when is each cut-off?** *Karan*
4. **May we message at night?** The 30-minute goal may conflict with quiet hours. *Ritu, Legal*
5. **Does STOP cover one brand or all brands?** We assume all. *Legal*
6. **Which brands and how many shipments join the pilot?** This sets cost and staffing. *Ritu*
