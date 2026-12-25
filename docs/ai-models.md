# AI model choice

Measured on 25 December 2026. All models are free.

## What the AI does
Rules on our server handle clear messages. AI reads only a masked message that the rules understand partly or not at all, and fills in a small form: intent, day, slot and language. It never writes to customers or to the TMS. So we need good Hinglish, Hindi and Tamil understanding, strict JSON and speed, not long answers.

## Result
| Model | Hard messages | New messages after a prompt fix | Typical time | Tokens per message | Free limits |
|---|---|---|---|---|---|
| **1. Qwen 3.8 27B (Groq)** | 26 of 30 | 8 of 9 | 0.4 s | about 540 | 100 a day, 8,000 tokens a minute |
| **2. GPT-OSS 120B (Groq)** | 24 of 30 | 6 of 9 | 0.6 s | about 850 | 100 a day, 8,000 tokens a minute |
| **3. Gemini 3.5 Flash-Lite** | 28 of 30 | 8 of 9 | 2 s, up to 6 s | about 530 | about 500 a day, 15 a minute |

The Groq limits come from its response headers. The Gemini limits are published figures that we have not measured.

## Why this order
- **Qwen first:** accuracy close to Gemini, five times faster, and private: Groq's terms say it does not train on our text. Its token use allows about 14 messages a minute.
- **GPT-OSS second:** less accurate, but also private, with its own daily quota.
- **Gemini last:** the most accurate and the largest quota, but Google may learn from free-tier text, and 2 of about 30 requests failed because it was busy.

Together they allow about 700 unclear messages a day. When all fail, the agent asks again and then passes the chat to a person.

## Limits of this test
- The sets are small, so a gap of one or two messages means little.
- We wrote the messages and the expected answers ourselves. Real chats will differ.
- We improved the rules and the prompt after seeing the first set, so only the 9 new messages were unseen.

The messages are in `evals/`: `hard_messages.jsonl`, `new_messages.jsonl` and `check_messages.jsonl`.

## Not used
**NVIDIA NIM:** its trial terms do not allow production use or personal data.
