# Safety and privacy

## Private data and AI
- Our own rules read each message first. AI sees only messages the rules cannot fully understand.
- **Never sent:** anything that may contain an address, and any reply to an address question.
- **Masked first:** phone numbers (also spelled out or in Hindi digits), emails, UPI IDs, links, card numbers, the customer's name and address words on file, and names introduced by phrases such as "my name is".
- **Limit:** a name we do not have on file, written with no such clue, can still get through. No filter catches every case.
- AI only fills in a small form. It has no tools, cannot write to the TMS and does not write replies, so tricking it cannot create a promise. A TMS change still needs a yes to our exact proposal.
- One chat can make at most 8 AI calls, so nobody can use up the daily quota alone.

## Logs
Every log line, including error traces, is cleaned before it is written: phones, emails, pincodes in URLs, keys, passwords, chat links and webhook addresses. Database errors do not show values. Names and typed addresses have no fixed pattern to clean, so our code never logs them.

## Promises
- Replies come from approved wording. A test checks that none of it offers a refund or discount.
- A second check runs on every message before it is sent. If a customer types "refund approved" inside an address, we do not repeat it; a person takes over.
- The console refuses a message from the desk that offers a refund or discount.

## STOP
- It works at any moment, in all four languages. We confirm once, then send nothing more.
- The block is saved on our side at once. The TMS opt-out follows, and is retried if the TMS is down.
- With real outreach, STOP in one chat ends that phone number's chats about other parcels for the same TMS account.
- Demo and test chats block only their own shipment, because all new sandbox shipments share one phone number.
- A change the customer confirmed before STOP is still completed, without a message.

## Access
- Customer chats open only through a signed link.
- The console uses one shared password plus the person's name, which the timeline records for every action. Phone numbers are hidden until someone asks, and the timeline records who did. Sessions last 12 hours, and changing the password logs everyone out. Failed and successful logins share a limit of 10 a minute.
- **Guests** can open the console without a password, but only on a demo server (`DEMO_ENABLED=true`). They can act in demo chats. Everywhere else they only read, with names, phones, typed addresses and customer chat links removed on the server. Every other action is refused by default, so a new one is closed to guests until we open it.
- Guests cannot touch chats from the automated test endpoints, and cannot take a chat from the team.
- A real launch needs a personal account per person, and no guests.
- TMS keys are encrypted in the database.
