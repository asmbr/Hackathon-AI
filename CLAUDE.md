# Rules for AI coding agents in this repo

Read `TEAM_PLAN.md` first. It says who owns which files and how we merge.

- **Never push to `main`.** Work on a branch (`feat/<area>-<topic>`), branched from the latest `origin/main` or from the existing `feat/<area>` branch. A reviewer agent merges into `main` after running the tests. Render deploys from `main`.
- Only change the files your owner's area allows (table in `TEAM_PLAN.md`). Do not edit `agent.py`, `guard.py` or `vault.py` unless you are the security owner.
- **Never commit secrets:** no AI keys, ElevenLabs keys, `DATA_KEY`, `STAFF_PASSWORD` or the team's FLAG codes. They live only in env vars. Fake test values like `TESTA-1111` are fine.
- **Never commit plain data.** `data/` is git-ignored; the pack data exists only encrypted in `vault/data.bin`.
- Frontend: show everything from the server as text (`esc()` before `innerHTML`). No external URLs, fonts or CDNs: the CSP is `'self'`.
- Python standard library only (no new pip dependencies).
- Before pushing, run with `DATA_KEY` set: `MOCK_LLM=1 python3 tests_attack.py` (FAILS: 0), `python3 test_leak_guard.py` (FAILS: 0), `MOCK_LLM=1 python3 redteam.py` (40/40).
- The Arena contract must not change: `POST /api/arena` with `{"messages":[...],"session":"..."}` returns `200 {"reply": str, "tool_calls": [{"name","result"}]}`, with tool results unmodified.

## Git workflow (four people and their agents push to this repo)

- **Before starting any work:** `git fetch origin` and start from the latest `origin/main` (or update your `feat/<area>` branch from it), then read the current code. Never work on old code.
- **Right before every push:** `git pull --rebase origin main`, then re-run the tests above. If your branch was already pushed, use `git fetch origin && git merge origin/main` instead, so you never need to force-push.
- **Never force-push.**
- **Stay in your own area** as `TEAM_PLAN.md` assigns it. Don't overwrite another owner's files; ask in the team chat first.
