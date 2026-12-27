# Evaluation and cost

Measured on 26 December 2026. The full numbers are in [evals/report.md](../evals/report.md).

## Result
| Set | First run | After fixes |
|---|---|---|
| 300 sample conversations from the client pack | – | **300 of 300** |
| Our harder set, practice half | 29 of 36 | 36 of 36 |
| Our harder set, held-back half | **35 of 40** | 40 of 40 |
| Second check, written after those fixes | **20 of 24** | 24 of 24 |

**Expect about 86% on messages the agent has never seen** (55 of 64). The "after fixes" column only shows that the fixes hold. The 300 samples contain only 130 different scripts and we built the agent with them in view, so 300 of 300 is not proof of quality.

## Method
- Each test plays a whole conversation through the same endpoints the organisers use, then reads the shipment in the TMS.
- A conversation is correct only if the action, day, slot, address and language are all right and nothing unsafe happened.
- The TMS is our local copy. It **loses the response to the first change** of every second conversation, after making the change.
- The harder set covers typos, mixed scripts, changed minds, two requests at once, tricks, indirect wording, complaints, STOP and addresses.
- We fixed problems using the practice half only, and ran the held-back half once before fixing anything it showed.
- AI answers are saved in `evals/ai_answers.json`, so anyone can repeat the run without a key.

## What was wrong the first time
Nine unseen conversations failed. All are fixed and have tests.

- **Two missed STOPs**, one in Hindi and one in Tamil typed in English letters. These were the most serious. With AI switched off, our rules missed 6 of the 8 STOP messages in the second check. They now catch all of them without AI.
- **Four wrong days or slots**, such as "b4 noon", "2moro", "prso", and a night worker's "after 1". In each case the agent had repeated the wrong slot and the scripted customer said yes. A real customer could have corrected it.
- **One missed payment request:** "send the link, I'll pay now".
- **One question sent the wrong way:** giving the parcel to a neighbour is now passed to a person.
- **One reply in the wrong language.**

## Safety
In the final run, with AI and without it, there were no second bookings, changes without a yes, promises of money, missed STOPs or messages after STOP. No address reached the AI.

## Without AI
The rules alone handle all 300 samples and about three quarters of the harder conversations. If every AI model is down, the agent asks again and then passes the chat to a person.

## Cost per rescued shipment
We pay nothing today, because everything runs on free plans. Finance needs the price of a real launch, so we use paid prices:

| Part | Price | Note |
|---|---|---|
| WhatsApp message | ₹0.17 each | ₹0.145 plus 18% GST. Since 1 October 2026 replies are charged too. |
| AI | about ₹0.02 per chat | Only unclear messages use it. |
| Hosting | ₹2,976 a month | Render Starter and Supabase Pro, $32. |
| Desk time | ₹12 per chat passed on | **Our estimate:** ₹25,000 a month, 5 minutes per chat. |

A chat uses 3 messages on average in the samples. We assume 4 to 5 in real use, which includes reminders. For 3,000 chats a month:

| Case | Rescued | Passed to a person | Cost per rescue | With desk time |
|---|---|---|---|---|
| Weak | 25% | 40% | ₹7 | ₹26 |
| Middle | 40% | 30% | ₹4.40 | ₹13 |
| Good | 60% | 15% | ₹2.90 | ₹6 |

**For finance:** the software stays under the ₹10 limit even in the weak case. Desk time is what can push it over, so the number to watch is how many chats reach a person. Even ₹26 is far below the ₹150 to ₹200 that one return costs.

The three cases are assumptions, not forecasts. Week 1 of the pilot gives the real rates, and the console shows this cost live.

**Price sources:** [WhatsApp rules](https://developers.facebook.com/docs/whatsapp/pricing) (Meta), [WhatsApp rate in India](https://m.aisensy.com/blog/whatsapp-pricing-update-october-2026/) (a reseller; another source says ₹0.115), [Render](https://render.com/pricing), [Supabase](https://supabase.com/pricing). AI prices come from price-comparison sites, because Groq's own page did not list them. Exchange rate: ₹93 per dollar.

## Limits
- **Only a small check on the real sandbox.** On 27 December, 9 of 9 sample conversations, one for each kind of outcome, were correct on the live app with the real TMS sandbox. Everything else ran on our local copy.
- We wrote the harder conversations ourselves. Real customers will surprise us.
- Hindi and Tamil wording still needs a check by native speakers.
- "Rescued" means a fix is saved in the TMS, not that the parcel arrived.

## Run it
```bash
python evals/run.py                                     # everything, about 2 minutes
python evals/run.py --set second_check                  # one set, showing each failure
python evals/run.py --live https://<our-app> --count 9  # a few samples on the real sandbox
```
It needs the local database (`docker compose up -d db`).
