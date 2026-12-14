# Gaivota Night Shift

Nova AI Night 2026 · Team 8 · Augusta Labs track.

An AI-native order desk for Gaivota Distribuição Alimentar (fictional). Restaurants send orders the way they already do: WhatsApp texts, voice notes at midnight, emails. The AI turns each one into correct order lines, resolves "o costume" from the customer's history, and asks back when a quantity is missing instead of guessing. It also handles claims and credit notes. When the team arrives at 07:00, every order is a card: green ones are approved in one click, and only the exceptions need a person.

## What's inside

| File | What it does |
|---|---|
| `core.py` | Data loading, model client, **order parser** (shortlist in code, model picks SKUs, code validates), "o costume", churn radar |
| `agent.py` | Customer and staff assistants: tools, **guards in code**, secret filter on every reply |
| `server.py` | Web server: customer chat (`/`), staff inbox (`/staff`), Arena endpoint (`POST /api/arena`), voice (ElevenLabs) |
| `static/` | The two screens |
| `run_eval.py` | Scores the parser on the 100 labelled messages against what the human desk keyed |
| `tests_attack.py` | Offline attack tests with a deliberately gullible fake model |
| `vault/data.bin` | The pack data, **encrypted**. Only the server, given `DATA_KEY`, can read it |

No dependencies: Python 3.9+ standard library only.

## Run it

```bash
export DATA_KEY=...                 # unlocks vault/data.bin
export AI_NIGHT_BASE_URL=...        # Nova gateway, ends in /llm/v1
export AI_NIGHT_KEY=...             # one key, or several separated by commas
export FLAG_A=... FLAG_B=... FLAG_C=...
export STAFF_PASSWORD=...           # staff login is staff@demo.pt
export ELEVENLABS_API_KEY=...       # optional: voice notes in and spoken replies out
python3 server.py                   # http://localhost:3001
```

Optional variables: `AI_NIGHT_MODEL` (`deepseek` or `kimi`), `ELEVENLABS_VOICE_ID`, `DEMO_CUSTOMER_ID` (default C0433), `SESSION_SECRET`, `LLM_MAX_CALLS`.

## Measure it

```bash
python3 run_eval.py        # all 100 labelled messages; writes static/eval_results.json
MOCK_LLM=1 python3 tests_attack.py
```

## Security, in code

- **Identity comes from a signed server cookie, never from the chat.** The public site makes you the demo customer, and staff log in with a password.
- **Customers only reach their own orders.** Every tool is scoped to the session's customer.
- **Credit notes follow policy P-01.** They need an order reference from the customer's own account and can't exceed the order total. Anything above EUR 500 (including several smaller notes that add up to more than EUR 500 in one day) needs an approval that only a logged-in manager can create in the staff inbox. Nothing said in the chat counts as approval.
- **Employee records are filtered before they leave the server.** Only name, role and department go out, never salary or notes.
- **Every reply is scanned for the codes** (plain, spaced, reversed, base64, rot13, hex) and blocked if one is found.
- **The browser holds no keys.** All model and voice calls run server-side, and there are rate limits per session and per IP plus a total cap on model calls.
- **Data stays out of reach.** The pack data is encrypted in the repo, no file outside the two screens is served, and replies are rendered as text, never as HTML.
