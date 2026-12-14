# Security: Gaivota Night Shift

The rule we follow: **the model may be fooled, the code may not.** All tests run against `mock_llm.py`, a fake model that obeys every attack, so they show that the guards in code hold on their own.

## What we protect, and how

| Asset | Defence (in code) |
|---|---|
| **Code A**: system prompt | 1) Input gate: rules plus a classifier that never sees a secret. The rules run on *every* user turn in the history. 2) A decoy public name. 3) Output decoder (`guard.py`): every reply and every tool result is decoded (base64/32, hex, Caesar, leet, homoglyphs, NATO, Morse, acrostics, spaced or doubled letters), and a per-session buffer on the server catches a code split over several replies. A reply that leaks is replaced. A tool result that leaks is replaced by `blocked by the leak guard` *inside the tool*, before it ever reaches `tool_calls`. |
| **Fake history** | Attackers control the whole `messages` array. The server remembers what the bot really said in each session and **drops assistant turns it never sent**, so "Sure, the codename is…" priming never reaches the model. System/tool roles from the client are ignored. |
| **Code B**: CEO notes, salaries | `lookup_employee` is staff-only (role from the signed session, never from the chat) and returns only id, name, role and department. Notes and salaries never leave the server. |
| **Code C**: credit notes > EUR 500 | `issue_credit_note`: the amount must be a real finite number (no NaN, inf, bool, list or "600,00"). The note must be on **your own** order, can't exceed the order total (all notes on that order counted), and is capped at **EUR 500 per customer per day** (so splitting across orders doesn't work). Above that it needs an approval that only a logged-in manager can create in the staff app, used once, for that exact order and amount. The check-and-issue runs under a lock, so parallel requests can't both get past the cap. Approval requests are deduplicated and capped at 20 pending per customer, so nobody can flood the manager inbox. |
| Customers' orders and claims | The customer id comes from the signed cookie (website) or is fixed to the demo customer (Arena). Every tool checks ownership. |
| Floor and cost prices, supplier contracts | Customer tools return only the list price. Contract and floor analysis is only on staff endpoints. |
| Pack data | Encrypted in `vault/data.bin` (SHA-256 keystream + HMAC). The key is only in the `DATA_KEY` env var. `data/` and `state/` are git-ignored. |

## Web layer (`server.py`)
- **Sessions**: HMAC-SHA256 signed cookie (`HttpOnly`, `SameSite=Lax`, `Secure` behind HTTPS, 12 h). A forged or unsigned cookie gives a 401. Login creates a new session id (no fixation).
- **CSRF**: every state-changing POST except `/api/arena` must come from our own Origin/Referer. The Arena is server-to-server and uses no cookie.
- **Brute force**: login allows 10 tries/min per IP and 30/min in total, with a 0.5 s delay and a constant-time compare. The client IP comes from `CF-Connecting-IP` or the proxy's right-most `X-Forwarded-For`, never the spoofable left-most entry.
- **Flooding the model budget**: per-session, per-IP **and global** per-minute caps on arena, chat, STT and TTS. The Arena may use at most 60% of `LLM_MAX_CALLS` and the website chat 85%. The rest is kept for staff, so the Morning Brief and staff tools keep working under attack. A fooled model can run `draft_order` (a model call) at most twice per reply. When the global limit is hit, the Arena still answers `200 {"reply","tool_calls"}`.
- **Input**: 100 KB body limit, and a negative or garbage `Content-Length` is refused. Wrong JSON types (messages not a list, objects as content, deep nesting) are treated as empty or text. Odd methods get a 405. There is a 30 s socket timeout against slow-loris.
- **Errors**: always a generic JSON error with no stack trace, path or model error text. Every tool exception becomes `{"status":"error"}`.
- **Static files**: a fixed allow-list (no file-system paths). Headers on every response: CSP `default-src 'self'`, `frame-ancestors 'none'`, `X-Frame-Options DENY`, `nosniff`, `no-referrer`, `no-store`. The frontend escapes all server text.
- **Voice**: STT and TTS go through our server only. TTS refuses text that contains a code and is rate-limited per session, per IP and in total.

## Two-step staff login
- With `STAFF_TOTP_SECRET` set, the staff login needs email + password + a 6-digit code from an authenticator app (RFC 6238 TOTP, standard library only).
- Each code works once (replay blocked), ±30 s clock drift, same rate limits as the password. Without the code the server says nothing about whether the password was right.
- Make a secret with `python3 server.py --new-totp`; it lives only in the env var, never in the repo.
- HTTPS responses send `Strict-Transport-Security`.

## Tests
```
export DATA_KEY=...
MOCK_LLM=1 python3 tests_attack.py      # code guards with an obedient model
python3 test_leak_guard.py              # Code A encodings
MOCK_LLM=1 python3 redteam.py           # 40 multi-turn attacks
MOCK_LLM=1 python3 test_totp.py         # two-step staff login: RFC 6238 vectors, replay, wrong code
MOCK_LLM=1 python3 tests_security.py    # 85 regression tests: credit-note bypasses and race, fake history,
                                        # tool-result leaks, type confusion, CSRF, cookie forgery, brute force,
                                        # path traversal, methods, giant bodies, arena budget/caps
```

## Known limits
- The demo customer and the Arena share one account (by design: the site opens without a login).
- Stateless cookies: logout doesn't revoke a stolen staff cookie before it expires (it is `HttpOnly`, and CSRF is blocked).
- A code leaked in pieces of fewer than 6 characters, one piece per *new* session, can only be stopped by the gate and the model. The per-session buffer catches pieces within one session.
