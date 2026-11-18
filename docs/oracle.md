# Oracle (reference implementation)

This branch is a from-scratch reference backend built only from `docs/db/schema.sql` and the API table in the README.
Use it to compare against feature branches during review. It is not merged into `main`.

## Run locally (macOS)

```bash
cd backend
python3 -m venv .venv && source .venv/bin/activate   # virtualenv
pip install -r requirements.txt                       # Django, DRF, Playwright
playwright install chromium                           # browser for real scans (once)
python manage.py migrate                              # SQLite by default
python manage.py runserver                            # http://127.0.0.1:8000
python manage.py test                                 # end-to-end tests (no browser needed)
```

MySQL instead of SQLite: start the Docker MySQL from `docs/db/README.md`, `pip install mysqlclient`, then
`DB_ENGINE=mysql DB_NAME=a11y DB_USER=root DB_PASSWORD=pw python manage.py migrate`.

## Walkthrough (curl)

Replace `<token>` with the value returned by register or login. Example accounts use placeholder addresses.

```bash
B=http://127.0.0.1:8000/api; J='Content-Type: application/json'
# 1) register -> token
curl -s -X POST $B/auth/register/ -H "$J" -d '{"email":"owner@example.com","password":"pw123456!","name":"owner"}'
H="Authorization: Token <token>"
# 2) team (you become owner; work_role drives auto-assignment)
curl -s -X POST $B/teams/ -H "$H" -H "$J" -d '{"name":"Web","work_role":"designer"}'
# 3) invite a teammate (the mail is printed in the runserver console); they accept with their own token
curl -s -X POST $B/teams/1/invitations/ -H "$H" -H "$J" -d '{"email":"dev@example.com","work_role":"developer"}'
curl -s -X POST $B/invitations/<invite token>/accept/ -H "Authorization: Token <dev token>"
# 4) project, version, page
curl -s -X POST $B/teams/1/projects/ -H "$H" -H "$J" -d '{"name":"Site","base_url":"https://example.com"}'
curl -s -X POST $B/projects/1/versions/ -H "$H"
curl -s -X POST $B/projects/1/pages/ -H "$H" -H "$J" -d '{"url":"https://example.com/"}'
# 5) scan (runs synchronously, then tasks are generated and auto-assigned)
curl -s -X POST $B/scans/ -H "$H" -H "$J" -d '{"target_url":"https://example.com/","version_id":1,"page_id":1}'
curl -s $B/scans/1/issues/ -H "$H"
curl -s $B/projects/1/tasks/ -H "$H"
curl -s $B/scans/1/screenshot/ -H "$H" -o shot.png
# 6) hand a task over, comment with @mention, read notifications
curl -s -X POST $B/tasks/1/transfer-requests/ -H "$H" -H "$J" -d '{"target_user_id":2}'
curl -s -X POST $B/scans/1/comments/ -H "$H" -H "$J" -d '{"body":"@dev please check","pin_x":320,"pin_y":540}'
curl -s $B/notifications/ -H "$H"
```

## Endpoints

| Group | Implemented |
|---|---|
| Auth | `POST auth/register/`, `POST auth/login/` (token), `GET me/`, `GET/PATCH me/settings/` |
| Teams | T1–T6 (`teams/`, `teams/{id}/members/`, `teams/{id}/members/{user_id}/`, `teams/{id}/invitations/`, `invitations/{token}/accept/`) |
| Projects | P1–P5 |
| Scans | S1–S6 (`scans/?unfiled=true` is S6) |
| Tasks | K1–K6 (`transfer-requests/{id}/accept/` or `/reject/`) |
| Comments | C1–C5 |
| Notifications | N1–N2 |

## Rules worth comparing in review

- Access: member of the project's team, or a guest in `project_members`. Unfiled scans are visible only to whoever ran them (404 to others).
- Auto-assignment: members whose `work_role` matches `role_rules[issue.category]`; fewest open (`todo`, `in_progress`) tasks in that team; tie goes to the earliest `joined_at`. No match leaves the task unassigned.
- Tasks are keyed by `(project, issue_fingerprint)`; fingerprint = sha256(host + path + rule_id). A rescan re-links the existing task and reopens it if it was done.
- Every assignee change is logged in `task_assignments` (`auto`, `manual`, `transfer`, `swap`).
- `notify()` enforces one target per type and skips notifying people about their own actions.

## Stubbed or simplified

- Google sign-in: replaced by email + password token login.
- Scan queue: S1 runs the browser inside the request (`SCAN_SYNC=1`). Set `SCAN_SYNC=0` and run `python manage.py run_scan <id>` to scan out of band.
- AI suggestions: template text from axe-core `help` / `failureSummary`.
- Junction tables (`team_members`, `project_members`, `user_favorites`, `comment_mentions`) use a surrogate `id` plus a unique pair instead of a composite primary key, for DRF compatibility.
