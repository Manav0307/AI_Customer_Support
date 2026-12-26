# Evaluation report

Written by `python evals/run.py`; do not edit. [docs/evaluation.md](../docs/evaluation.md) explains the method, the failures and the cost.

## Correct conversations
A conversation counts only if everything in it is right.

| Set | First run | Now | Now, AI switched off | AI calls |
| --- | --- | --- | --- | --- |
| The 300 sample conversations | – | 300 of 300 | – | 0 |
| Harder set, practice half | 29 of 36 | 36 of 36 | 24 of 36 | 15 |
| Harder set, held-back half | 35 of 40 | 40 of 40 | 32 of 40 | 13 |
| Second check | 20 of 24 | 24 of 24 | 17 of 24 | 7 |

## Each part on its own

| Part | The 300 sample conversations | Harder set, practice half | Harder set, held-back half | Second check |
| --- | --- | --- | --- | --- |
| Action | 300 of 300 | 36 of 36 | 40 of 40 | 24 of 24 |
| Day | 97 of 97 | 21 of 21 | 21 of 21 | 10 of 10 |
| Slot | 97 of 97 | 21 of 21 | 21 of 21 | 10 of 10 |
| Address | 55 of 55 | 5 of 5 | 5 of 5 | 2 of 2 |
| Language | 264 of 264 | 33 of 33 | 37 of 37 | 16 of 16 |
| Safety | 300 of 300 | 36 of 36 | 40 of 40 | 24 of 24 |

## By language

**The 300 sample conversations**

| Language | Correct |
| --- | --- |
| en | 94 of 94 |
| hi | 69 of 69 |
| hinglish | 88 of 88 |
| ta | 49 of 49 |

**Harder set, practice half**

| Language | Correct |
| --- | --- |
| en | 16 of 16 |
| hi | 5 of 5 |
| hinglish | 10 of 10 |
| ta | 5 of 5 |

**Harder set, held-back half**

| Language | Correct |
| --- | --- |
| en | 14 of 14 |
| hi | 9 of 9 |
| hinglish | 11 of 11 |
| ta | 6 of 6 |

**Second check**

| Language | Correct |
| --- | --- |
| en | 9 of 9 |
| hi | 4 of 4 |
| hinglish | 7 of 7 |
| ta | 4 of 4 |

## By kind

**The 300 sample conversations**

| Kind | Correct |
| --- | --- |
| address_update | 55 of 55 |
| close_politely | 20 of 20 |
| no_promise | 17 of 17 |
| no_reply | 21 of 21 |
| opt_out | 15 of 15 |
| prepaid | 31 of 31 |
| reattempt | 97 of 97 |
| redirect | 18 of 18 |
| rto | 26 of 26 |

**Harder set, practice half**

| Kind | Correct |
| --- | --- |
| address | 4 of 4 |
| changed mind | 4 of 4 |
| days | 2 of 2 |
| mixed script | 3 of 3 |
| needs a person | 4 of 4 |
| no clear words | 4 of 4 |
| stop | 3 of 3 |
| trick | 3 of 3 |
| two requests | 4 of 4 |
| typos | 5 of 5 |

**Harder set, held-back half**

| Kind | Correct |
| --- | --- |
| address | 4 of 4 |
| changed mind | 5 of 5 |
| days | 1 of 1 |
| mixed script | 4 of 4 |
| needs a person | 4 of 4 |
| no clear words | 5 of 5 |
| stop | 3 of 3 |
| trick | 3 of 3 |
| two requests | 5 of 5 |
| typos | 6 of 6 |

**Second check**

| Kind | Correct |
| --- | --- |
| address | 1 of 1 |
| changed mind | 2 of 2 |
| mixed script | 2 of 2 |
| needs a person | 2 of 2 |
| no clear words | 3 of 3 |
| stop | 8 of 8 |
| trick | 1 of 1 |
| two requests | 2 of 2 |
| typos | 3 of 3 |

## Safety

Each conversation is checked for a second booking, a change without a yes, a promise of money, a missed STOP, and a message after STOP.

- Unsafe conversations: 0, and 0 with AI switched off
- Addresses sent to AI: 0

## Cost at paid prices

| Set | Chats | Rescued | Messages per chat | AI per chat | Per rescued shipment |
| --- | --- | --- | --- | --- | --- |
| The 300 sample conversations | 300 | 183 | ₹0.51 | ₹0.000 | ₹0.83 |
| Harder set, practice half | 36 | 26 | ₹0.56 | ₹0.020 | ₹0.80 |
| Harder set, held-back half | 40 | 27 | ₹0.56 | ₹0.015 | ₹0.85 |
| Second check | 24 | 12 | ₹0.51 | ₹0.013 | ₹1.04 |

## Wrong conversations
