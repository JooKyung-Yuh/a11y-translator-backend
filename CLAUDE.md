# CLAUDE.md — A11y Translator backend

Django 5.2 + DRF backend for URL-based accessibility scanning (Playwright + axe-core) and designer–developer collaboration:
team → project → version/page → scan → issue → task (auto-assigned by role) → pinned comments → notifications.

## Branches (read this first)

| Branch | What it is | Who |
|---|---|---|
| `main` | Verified code only. Spec, schema, commit rules | merge from `development` |
| `development` | Practice branch: teammates' PRs merge here after review | team |
| `feat/b-projects-scans` (PR #3 → development) | Teammate B: projects, scans, scan worker (B-01–B-11) | Fury48 |
| `feat/c-tasks-comments` (PR #4 → feat/b-projects-scans) | Teammate C: tasks, comments (C-01–C-10), stacked on B | BaekJunha12 |
| `integration` | B + C + **A apps added by JooKyung** (accounts, teams, notifications). Whole flow runs | JooKyung |
| `oracle` | Independent from-scratch reference implementation off `main`, for comparing against teammates' code. Never merged | JooKyung |

`oracle` and the teammates' code solve the same spec independently. Use `oracle` as the answer key when reviewing PRs; do not copy it into their branches.

## Run locally (macOS)

```bash
cd backend
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python -m playwright install chromium        # browser for the scan worker
python manage.py migrate                     # SQLite by default
python manage.py runserver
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

## Status at hand-off (2026-11-18)

`integration` branch:
- A apps added: custom User (`users`), user_identities/settings/favorites, teams/team_members/team_invitations/project_members, notifications. Endpoints A1(stand-in)–A3, T1–T6, N1–N2. Smoke tests in `teams/tests.py`.
- Full suite: 392 tests, 390 pass. 2 failures in `scans.test_runner` (`test_redirect_into_a_blocked_address_is_stopped`, `test_every_hop_of_a_redirect_chain_is_checked`) were seen only in the cloud sandbox, which forces all traffic through an HTTPS proxy. **Re-run them on the Mac first**; if they still fail, it is B's redirect-blocking code, not the A apps.
- Not done: Google OAuth, async scan queue (scans run inside the request), MySQL run of the full suite.

`oracle` branch: all 22 tables + every endpoint, 4 end-to-end tests pass, a real scan of a local test page produced 5 issues and auto-assigned tasks. Simplifications: same auth stand-in, synchronous scan, template (non-AI) suggestions.

## Next steps

1. On the Mac: check out `integration`, run the setup above, run the full test suite, then the curl walkthrough in `docs/oracle.md` against `integration` too.
2. Decide how A reaches `development`: open a PR `integration`-only A commit → development after PR #3 and #4 merge (the A commit is `[feat] Add accounts, teams and notifications apps`).
3. Review PR #3 (B) then PR #4 (C) against `oracle` and the task list (B-xx / C-xx IDs in PR titles).
4. Later: Google OAuth, Celery + Redis for scans, MySQL in CI, `makemigrations --check` + tests in the GitHub workflow.
