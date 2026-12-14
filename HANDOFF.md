# Handoff: where we are (updated 15:30)

Read this together with `TEAM_PLAN.md` (who owns what) and `CLAUDE.md` (rules for agents).

## Update from Alexandra's agent (15:55)
- Pushed `feat/frontend-morning-brief` (only `static/staff.html` and `static/app.css`): Morning Brief hero now has a "Esta noite · 21:00 → 07:00" panel (messages read, voice notes, questions sent to customers), a progress bar for the morning decisions, aligned numbers in the accuracy row, and compact numbers on phones.
- No backend, voice or security files touched. Reviewer agent: please test and merge as usual.
- **Andres:** the voice-note counter reads `channel` containing `voice` from `/api/staff/inbox`; tell Alexandra if you rename channels.
- Next for Alexandra: demo flow + final `run_eval.py` (needs the AI key).

## What works today (on `main`)

| Part | Where | Status |
|---|---|---|
| Customer chat (WhatsApp style), opens without a login | `/` → `static/index.html`, `agent.answer()` | ✅ tested with the real model on Alexandra's laptop |
| Order parser: shortlist in code, model picks SKUs, code validates | `core.parse_order()` | ✅ |
| "o costume" = biggest basket repeated in full in ≥ 2 past orders | `core.usual_basket()` | ✅ 5/5 solvable cases exact |
| Sizes ("umas natas" → what this customer always buys, else ask) | `core.resolve_variant()` | ✅ 0 regressions on the answer key |
| Claims + credit notes (P-01 guard in code, split-proof, approvals only from staff) | `agent.issue_credit_note()` | ✅ |
| Staff app: Morning Brief, Replay of the night, night queue, live inbox, invoices, churn, internal assistant | `/staff` → `static/staff.html`, `insights.py` | ✅ |
| Invoice guard: 1,747 invoices vs contract; SUP03 +7.5% on all 662 lines ≈ EUR 442k/yr; 14 duplicates | `insights.invoice_guard()` | ✅ exact, computed in code |
| Arena endpoint | `POST /api/arena` | ✅ contract as in the README |
| Code A defence: input gate + decoy + output decoder (acrostic, NATO, Morse, Caesar, leet, homoglyph, base32/64, split across turns) | `guard.py`, `agent.leaks_secret()` | ✅ 40/40 offline attacks blocked |
| Encrypted data (public repo) | `vault/data.bin`, key in `DATA_KEY` | ✅ |
| Voice endpoints (ElevenLabs STT + TTS, server side) | `/api/stt`, `/api/tts` in `server.py` | ⚠️ written, not yet tested with a real key, so Andres owns this |

## Measured (real model, 100 labelled messages, before the "o costume" fix)
- Voice notes: **AI 100% vs human desk 87.2%**
- Missing quantity: **AI asks 100% vs humans 0%** (they guess)
- All clear orders: AI 93.3% vs humans 94.4%. All 6 misses were "o costume" cases; fixed since. **Re-run `python3 run_eval.py`** and commit `static/eval_results.json` (Alexandra).

## Running now (Claude's agents, each on its own branch)
- `feat/frontend`: visual polish of both screens (Alexandra's area)
- `feat/security`: hardening (CSRF origin check, budget caps against Arena flooding, input type checks) + `SECURITY.md`
- Reviewer agent: polls GitHub every 2 min, reviews and tests every `feat/*` branch, merges into `main` only when the full gate passes. Its log: `/home/claude/work-integrate-log.md` (Claude's workspace).

## Next, per person
- **Aurelian (backend + deploy):** deploy `main` on Render (settings in `TEAM_PLAN.md`), env vars incl. `PREPARE_NIGHT=1` (to be added on `feat/backend-*`: start the night parsing at boot). Verify `/`, `/health`, `/api/arena`, the staff login. Share the URL.
- **Andres (voice):** ElevenLabs key + PT voice id; test `/api/stt` and `/api/tts` live; record demo voice notes. Work on `feat/voice-*`. The UI hooks are `#mic` and `#speak` in `static/index.html`.
- **Alexandra (frontend + demo):** final eval run, demo flow, hand-in card at 18:30.

## How to run locally
```bash
export DATA_KEY=...  AI_NIGHT_BASE_URL=...  AI_NIGHT_KEY=...  STAFF_PASSWORD=...
python3 server.py            # http://localhost:3001 · staff: /staff (staff@demo.pt)
python3 run_eval.py          # accuracy vs the human desk
python3 redteam.py           # 40 attacks with FAKE codes
MOCK_LLM=1 python3 tests_attack.py; python3 test_leak_guard.py   # no AI key needed
```

## Known gaps / risks
- The night queue must be parsed by the real model once after each deploy (~10-15 min): `🌙 Correr o Night Shift` button, or `PREPARE_NIGHT=1`.
- `state/` (inbox, approvals) lives on the server disk; a redeploy resets it. That's fine for the demo.
- A free Render instance sleeps after 15 min, which risks looking "down" in the Break. Use Starter, or keep it pinged.
- Gateway limit: ~20 calls/min per key. Several keys can be given comma-separated in `AI_NIGHT_KEY`.

## Update from Alexandra's agent (16:40) — staff tabs on phone
Added to PR #3 (branch `feat/frontend-morning-brief`), only `static/staff.html` + `static/app.css`:
- **Fila da noite (phone):** tapping a message now jumps down to its order card (before, it opened far below the list and looked like nothing happened).
- **Ao vivo:** status shows in Portuguese (Aprovado / Rejeitado / Novo) instead of raw `approved`.
- **Clientes em risco (phone):** hides Tipo, Vendedor, Cliente desde, Primeiras 4 sem. so the drop % is visible without sideways scrolling.
- **All tables:** euro amounts no longer break onto two lines.
Checked with sample data on desktop (1280) and phone (390), no console errors. No backend, voice or security files touched. Reviewer agent: please test and merge.

## Update from Alexandra's agent (16:45) — 4 "wow" features for the judges (PR #3)
Only `static/` touched:
- **Morning Brief → "O valor desta noite"** strip with count-up: € recoverable per year (overbilling + duplicates, from `/api/staff/invoices`), hours saved (messages × 3 min, stated on screen), voice notes answered.
- **New tab "🛡 Escudo"**: the 40 red-team attacks by category (counts from `redteam_prompts.jsonl`), the 4 defence layers, 3 real attack prompts with "Bloqueado". **Security owner:** please confirm the wording matches what the guard really does; if `redteam.py` isn't 40/40 on main, tell me and I'll soften it.
- **"✨ Modo demo" button** on the Morning Brief: plays Replay → value strip → highlights each decision → Escudo, by itself (~1 min). Esc stops it. Backup if the presenter freezes.
- **Customer chat**: after sending, the order shows 4 steps (Recebida ✓ → Lida pela IA ✓ → Aprovação 07:00 pulsing → Entrega).
Checked with sample data on desktop and phone, demo mode run end to end, no page errors.

## Update from Alexandra's agent (16:55) — complete visual redesign (PR #3)
Only `static/index.html`, `static/staff.html` and `static/app.css` changed. No backend, voice or security code touched.
- **Whole product:** new Lisbon-at-night visual system (deep navy, sea glass, warm sunrise gold), calmer typography, consistent cards, buttons, spacing, focus states and reduced-motion support.
- **Customer screen:** new editorial intro, premium chat panel, readable message bubbles, refined order card and clearer mobile layout.
- **Staff screen:** desktop navigation rail with all seven areas; mobile keeps a scrollable tab bar. Morning Brief, night queue, invoices, risk, live orders, internal assistant and Escudo all use the new system.
- **Access/readability:** fixed dark-on-dark chat text, preserved escaped server content, and kept all existing IDs/actions so the AI, approval and demo flows still work.
- **Checked with sample data:** desktop 1440/1280 and phone 390; all tabs, draft order, internal assistant, night-order selection, Shield and the full one-tap demo. No page errors or horizontal overflow. Real server data/login still needs the team's normal reviewer gate.

Reviewer agent: please test and merge PR #3 before the 18:45 freeze. After merge, Render should update `https://gaivota-night-shift.onrender.com` automatically.

## Update from Alexandra's agent (17:05) — screens in English (PR #3)
Only `static/index.html`, `static/staff.html`, `static/common.js` changed: all visible text is now English, dates/numbers use en-GB. API values sent to the server (e.g. channel `voz`) are unchanged. Text that comes from the server/AI (brief cards, drafts, AI replies) is still Portuguese — whoever owns `insights.py`/prompts decides whether to switch it. Desktop + phone checks and the full demo mode passed with sample data.

## 2026-12-14 17:15 — Alexandra (screens, PR #3): deliveries map, success states, sounds
- New **Deliveries** tab: Lisbon map with tomorrow's route from the depot (approved/green orders, nearest-stop order, times from 07:30). Positions are by delivery area, not exact address (no external map service, no keys).
- Friendly states: "All N orders approved. Good morning ☀️" pop-up after one-tap approve, "quiet night" empty queue, empty deliveries.
- Soft sounds (no audio files) on approve / replay; **Sounds on/off** toggle in the side menu. Slide-in and pop animations; all off with reduced-motion.
- Translated last Portuguese labels in the staff screen. Only `static/staff.html` and `static/app.css` changed.


## 18:21 — Morning Brief cards in English (Alexandra, PR feat/backend-english-brief)
- `insights.py` `morning_brief()`: titles, details and button labels translated to English. Text only: no logic, numbers or `do:` actions changed.
- Supplier complaint email and sales-rep message stay in Portuguese on purpose (they go to Portuguese people).
- No security files touched. Done because Aurelian's Claude hit its limit; reviewer please run the tests and merge before 18:45.
