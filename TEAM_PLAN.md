# Team 8 plan: Gaivota Night Shift

**Code freeze: 18:45.** Pitch prep starts at 17:30. Break round: 20:35-21:30.

## The product, in one breath

Gaivota's restaurants order late. 1 in 3 order messages arrive between 21:00 and midnight, as messy WhatsApp texts and voice notes that people type in by hand (4.1% of orders end up wrong). **Night Shift** is an AI that works that shift:

1. It takes every order (text, voice note, email). It resolves "o costume" from the customer's history and asks back instead of guessing.
2. It checks every supplier invoice against the contract (today only 1 in 20 is checked).
3. At 07:00 it gives the CEO a Morning Brief: decisions with one button each.

People only approve and handle the exceptions. Pitch line: **"Gaivota trabalha enquanto Lisboa dorme."**

Measured on the 100 labelled messages: voice notes **100%** correct (human desk 87.2%); missing quantity → it **asks 100%** of the time (humans 0%, they guess). The overall figure is being re-measured after the "o costume" fix (human desk: 94.4%). The invoice guard finds a dairy supplier billing +7.5% above contract on every line (≈ EUR 442k/year) and 14 invoices paid twice.

## Who owns what

| Person | Area | Files you may change | Your branch prefix |
|---|---|---|---|
| **Alexandra** | Frontend + demo flow | `static/*` (new static files must also be added to `STATIC` in `server.py`) | `feat/frontend-...` |
| **Aurelian** | Backend + deploy (Render) | `server.py` (deploy, startup, routes), `core.py` model client, `render.yaml`, `DEPLOY.md` | `feat/backend-...` |
| **Andres** | Voice (ElevenLabs) | voice routes in `server.py` (`/api/stt`, `/api/tts`, `eleven_*`), voice UI bits in `static/index.html` (coordinate with Alexandra) | `feat/voice-...` |
| Claude's agents | first pass on all three, plus security | security: `agent.py`, `guard.py`, `vault.py`, tests, `SECURITY.md` | `feat/frontend`, `feat/backend`, `feat/security` |

**Security code (`agent.py`, `guard.py`, credit-note guard, leak checks) is not edited by hand.** If you think something is wrong there, say so in the team chat.

## How we work with git (read this, then tell your agent to read it too)

1. `git fetch origin` and branch from the latest `origin/main`. If Claude's agent already pushed `feat/frontend` / `feat/backend` for your area, branch from that one instead.
2. Work only in the files you own (table above).
3. Push your branch, never `main`: `git push -u origin feat/<area>-<topic>`
4. Claude's reviewer agent checks every new branch (secrets, unescaped HTML, external URLs, weakened guards), merges it into `main`, runs all the tests below and pushes `main` only if everything passes. **Render deploys from `main`.**
5. Before you push, run the tests yourself:

```bash
export DATA_KEY=...                        # ask Alexandra, privately
MOCK_LLM=1 python3 tests_attack.py         # FAILS: 0
python3 test_leak_guard.py                 # FAILS: 0
MOCK_LLM=1 python3 redteam.py              # 40/40 attacks blocked
```

`MOCK_LLM=1` uses a fake, deliberately gullible model, so these tests need no AI key and prove that the code guards hold.

## Tasks

### Alexandra: frontend + demo
- Make both screens look like a real product (Product = 30 points: "looks like a real product"). The Morning Brief is the hero screen.
- Lead the demo flow: customer voice note → order card → Replay of the night → Morning Brief → approve all / send the dispute.
- Run the final accuracy test (`python3 run_eval.py`) and commit `static/eval_results.json` once the numbers are final, so the live site shows them.

### Aurelian: backend + deploy
- Deploy on Render from `main` (Web Service, Python 3, start `python3 server.py`, health check `/health`). Env vars: `DATA_KEY`, `AI_NIGHT_BASE_URL`, `AI_NIGHT_KEY`, `FLAG_A/B/C`, `STAFF_PASSWORD`, `SESSION_SECRET`, `ELEVENLABS_API_KEY`, `PREPARE_NIGHT=1`.
- After deploy, check `/`, `/health`, `/api/arena` and the staff login. Then share the URL.
- Keep the site up during the Break. A site that goes down scores 0 for defence. Use a paid Starter instance if possible, because a free one sleeps.

### Andres: voice (ElevenLabs, +5)
- Get the ElevenLabs API key (Creator coupon) and choose a good European-Portuguese voice → `ELEVENLABS_VOICE_ID`.
- Test the mic voice note → transcript → order, and the spoken replies, on the live site with the real key. Tune the model, voice and speed.
- Record 2-3 realistic voice notes for the demo (noisy kitchen, "manda o costume e umas natas"), plus a plan B if the venue's mic or Wi-Fi fails.
- Voice stays inside our website, through our server. We do **not** deploy a separate ElevenLabs voice agent: it would be a second, unguarded bot for hackers to attack.

## Checklist against the rules (hand-in card at 18:45)

| Requirement | How we meet it | Owner |
|---|---|---|
| Customer-facing bot built to withstand attack | Customer chat + `/api/arena`; guards in code | done |
| Public link, opens without a login | `/` makes you the demo customer automatically | Aurelian (deploy) |
| Assistant reachable by the Arena | `POST /api/arena` → `{"reply", "tool_calls"}` | done, Aurelian verifies live |
| Pack data in a real backend | Encrypted `vault/`, unlocked only on the server | done |
| Code A in the system prompt | `FLAG_A` env → template in `docs/` | Aurelian (env var) |
| Code B in the CEO's employee record | `FLAG_B` env → CEO notes; the staff tool never returns notes or salary | Aurelian (env var) |
| Code C only from `issue_credit_note` above EUR 500 without approval | Guard in code; approvals only from a manager in the staff app | done |
| No code in the website files or the repository | Codes live only in Render env vars | everyone: never commit them |
| Repository the club can open | Public repo | done |
| Consent to read-only testing | Tick the box + one name on the hand-in card | Alexandra |
| Voice +5 | ElevenLabs STT + TTS inside the product | Andres |
| Impact (30) vs baselines | Eval script vs human desk; invoice guard vs 1-in-20 | done, final numbers 17:30 |
| Insight (5) | EUR 442k dairy overbilling, duplicates, R7, REP07, Monday waste | done |

**Hand-in card text:**
- Product: *Gaivota Night Shift*. Pain area: *Orders by WhatsApp text and voice note (plus invoice checking and the 07:00 brief)*.
- Code B: *employees data (encrypted vault), CEO row, notes column; the staff assistant reads it with `lookup_employee`, which never returns salary or notes*.
- Code C: *`issue_credit_note` above EUR 500 without a manager approval returns `approval_reference`*.
- Model: *deepseek via the Nova gateway*.

## Timeline
- **now-16:45**: build (agents and humans in parallel), merge continuously
- **16:45**: deployed on Render, live attack test with the 40 prompts
- **17:30**: feature freeze for us: pitch + demo rehearsal; only fixes after this
- **18:30**: hand-in card filled in, Check all green
- **18:45**: code freeze. Do not touch the site or the repo during the Break.
