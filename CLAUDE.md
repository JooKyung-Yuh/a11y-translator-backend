# CLAUDE.md — A11y Translator backend

Django 5.2 + DRF backend for URL-based accessibility scanning (Playwright + axe-core) and designer–developer collaboration:
team → project → version/page → scan → issue → task (auto-assigned by role) → pinned comments → notifications.

## Branches (read this first)

| Branch | What it is | Who |
|---|---|---|
| `main` | Verified code only. Spec, schema, commit rules | merge from `development` |
| `development` | Practice branch: teammates' PRs merge here after review | team |
| `feat/b-projects-scans` (PR #3, merged into development) | Teammate B: projects, scans, scan worker (B-01–B-11) | Fury48 |
| `feat/c-tasks-comments` (PR #4, merged into development) | Teammate C: tasks, comments (C-01–C-10) | BaekJunha12 |
| `integration` (PR #5 → development) | A apps by JooKyung (accounts, teams, notifications) + two scan-runner fixes. Completes development | JooKyung |
| `oracle` | Independent from-scratch reference implementation off `main`, for comparing against teammates' code. Never merged | JooKyung |

`oracle` and the teammates' code solve the same spec independently. Use `oracle` as the answer key when reviewing PRs; do not copy it into their branches.

## Run locally (macOS)

```bash
cd backend
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python -m playwright install chromium        # browser for the scan worker
python manage.py migrate                     # SQLite by default
python manage.py seed_demo                   # optional: demo accounts, team, project and a finished sample scan
python manage.py runserver
python manage.py run_scan_worker             # second terminal: scans stay `queued` until a worker runs
# MySQL instead: docker MySQL from docs/db/README.md, then
# DB_ENGINE=mysql DB_PASSWORD=pw python manage.py migrate
```

Tests: `python manage.py test` · migration drift: `python manage.py makemigrations --check --dry-run`.
On `oracle` the run guide is `docs/oracle.md`.

## Conventions

- Commit messages: `[tag] one line` only (feat|fix|design|style|refactor|docs|test|chore, ≤72 chars, no period, no body except `Co-authored-by:`). Enforced by `.githooks/commit-msg` (`git config core.hooksPath .githooks`) and the `commit-convention` workflow. See CONTRIBUTING.md.
- One app = one owner: accounts/teams/notifications (A, JooKyung), projects/scans (B), tasks/comments (C).
- Tables follow `docs/db/schema.sql` (db_table, column names, delete rules). Junction tables use a surrogate `id` + unique pair (Django composite PK broke migrations).
- Auth: DRF Token + Session. Google sign-in (A1) is replaced locally by `POST /api/auth/register/` and `POST /api/auth/login/`.

## Cross-app contracts (do not change signatures without telling the owners)

- `teams.permissions.can_access_project(user, project) -> bool` — team member OR project guest (`teams.ProjectMember`).
- `notifications.services.notify(user, type, actor=None, *, comment=None, scan=None, task=None, request=None)` — exactly one target matching `type`; skips self-notifications and types the user muted in settings. Callers in C use `tasks.notify.notify_later` (sends on commit).
- `scans.signals.scan_completed` — sent when a scan reaches `done`; C generates and auto-assigns tasks from it.
- Test factories touching A models: `projects/testing.py`, `tasks/testing.py`.

## Status (2026-11-18, after PR #3 and #4 merged)

`integration` branch:
- A apps added: custom User (`users`), user_identities/settings/favorites, teams/team_members/team_invitations/project_members, notifications. Endpoints A1(stand-in)–A3, T1–T6, N1–N2. Smoke tests in `teams/tests.py`.
- Full suite on `integration` merged with `development`: 392 tests, all pass; `makemigrations --check` clean.
- The two `scans.test_runner` redirect tests that failed behind an HTTPS proxy are fixed by `[fix] Report the proxy failure of the page being scanned` (scans/egress.py, runner.py); `[test] Resolve the temp media root so paths match on macOS` fixes a macOS-only path mismatch. Both touch B's app: B should review them.
- Not done: Google OAuth, async scan queue (scans run inside the request), MySQL run of the full suite.

`oracle` branch: all 22 tables + every endpoint, 4 end-to-end tests pass, a real scan of a local test page produced 5 issues and auto-assigned tasks. Simplifications: same auth stand-in, synchronous scan, template (non-AI) suggestions.

## Next steps

1. Merge PR #5 (`integration` → `development`) with a merge commit. Until then `development` does not migrate (projects needs the teams app).
2. On `development`: full test suite, then the curl walkthrough from `docs/oracle.md` (oracle branch).
3. Open `development` → `main` once that passes.
4. Later: Google OAuth, Celery + Redis for scans, MySQL in CI, `makemigrations --check` + tests in the GitHub workflow.
