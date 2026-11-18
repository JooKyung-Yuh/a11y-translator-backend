# A11y Translator — Backend

Django REST API for URL-based accessibility scanning (axe-core) and designer–developer collaboration on the results:
teams and projects, a task checklist generated from scan issues, role-based task assignment, and Figma-style pinned comments.
Current state: project skeleton only. No endpoint is implemented yet.

## Setup

Requires Python 3.10+.

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r backend/requirements.txt
python backend/manage.py migrate
python backend/manage.py seed_demo          # optional: demo accounts (one per work role), a team, a project, a sample scan
python backend/manage.py runserver
python backend/manage.py run_scan_worker    # second terminal: scans stay "queued" until a worker runs
```

Once per clone, enable the commit message check (see [CONTRIBUTING.md](CONTRIBUTING.md)):

```bash
git config core.hooksPath .githooks
git config commit.template .gitmessage
```

## Structure

| Path | Owns |
|---|---|
| `backend/config/` | settings, root URLs |
| `backend/scans/` | S1–S6 (accessibility scan) |
| `backend/tasks/` | K1–K6 (tasks, auto-assignment, transfer / swap), `role_rules` |
| `backend/comments/` | C1–C5 (comments) |
| `docs/db/` | database schema v2 and ERD (see [`docs/db/README.md`](docs/db/README.md)) |

Apps for accounts (A), teams (T), projects (P), tasks (K) and notifications (N) are not created yet.

## Domain model

Ownership runs **team → project → version / page → scan → issue**. Every scan result belongs to exactly one team through its project,
except an *unfiled* scan (no project yet), which belongs to the user who ran it until it is filed.

| Area | Tables | Notes |
|---|---|---|
| Accounts | `users`, `user_identities`, `user_settings`, `user_favorites` | Google sign-in via `user_identities` |
| Teams & access | `teams`, `team_members`, `team_invitations`, `project_members` | `team_members` is the user↔team junction; holds `permission_role` (owner/admin/member) and `work_role` (designer/developer/pm/qa). `project_members` is for outside guests only |
| Projects & scans | `projects`, `project_versions`, `project_pages`, `scans`, `issues`, `issue_elements`, `issue_suggestions` | A project belongs to one team (FK, not a junction). Issues are a read-only snapshot of one scan |
| Tasks | `tasks`, `task_assignments`, `task_transfer_requests`, `role_rules` | Work state lives on tasks, not issues. Re-scans attach to the same task via `issue_fingerprint` |
| Collaboration | `comments`, `comment_mentions`, `notifications` | Comments pin to a scan screen and may point at an issue or a task |

Access rule: a user can open a project if they are in `team_members` for its team **or** in `project_members` for that project.

ERD and full DDL: [`docs/db/`](docs/db/).

## API

Groups marked *planned* have no app or route yet.

### Accounts (A) — planned

| # | Method | Path | Description |
|---|---|---|---|
| A1 | POST | `/api/auth/google/` | Sign in with Google; creates `users` + `user_identities` on first login |
| A2 | GET | `/api/me/` | Current user, teams and roles |
| A3 | PATCH | `/api/me/settings/` | Update `user_settings` (WCAG level, explain role, notification toggles) |

### Teams (T) — planned

| # | Method | Path | Description |
|---|---|---|---|
| T1 | POST | `/api/teams/` | Create a team; creator becomes `owner` |
| T2 | GET | `/api/teams/` | Teams the current user belongs to |
| T3 | GET | `/api/teams/{team_id}/members/` | Members with `permission_role` and `work_role` |
| T4 | PATCH | `/api/teams/{team_id}/members/{user_id}/` | Change a member's permission or work role (owner/admin) |
| T5 | POST | `/api/teams/{team_id}/invitations/` | Invite by email to the team, or to one project as a guest (`project_id`) |
| T6 | POST | `/api/invitations/{token}/accept/` | Accept an invitation; adds a `team_members` or `project_members` row |

### Projects (P) — planned

| # | Method | Path | Description |
|---|---|---|---|
| P1 | GET / POST | `/api/teams/{team_id}/projects/` | List / create projects in a team |
| P2 | GET | `/api/projects/{project_id}/` | Project detail with pages, versions and latest scans |
| P3 | POST | `/api/projects/{project_id}/versions/` | Start a new version (next `version_no`) |
| P4 | POST | `/api/projects/{project_id}/pages/` | Register a page URL |
| P5 | POST | `/api/scans/{scan_id}/file/` | Move an unfiled scan into a project (sets `version_id`, `page_id`, `filed_at`) |
| P6 | DELETE | `/api/projects/{project_id}/` | Delete the project with its versions, pages, scans, tasks and comments (team owner / admin or the creator) |

### Scans (S)

| # | Method | Path | Description |
|---|---|---|---|
| S1 | POST | `/api/scans/` | Request a scan for a URL (`target_url`; optional `version_id` + `page_id`). Returns `status = queued` |
| S2 | GET | `/api/scans/{scan_id}/` | Scan status (`queued`/`running`/`done`/`failed`) + overall summary |
| S3 | GET | `/api/scans/{scan_id}/issues/` | Issue list (`severity`, `category`, `rule_id` filters) |
| S4 | GET | `/api/scans/{scan_id}/issues/{issue_id}/` | Issue detail with elements, role-based suggestions and linked task |
| S5 | GET | `/api/scans/{scan_id}/screenshot/` | Full-page screenshot (PNG) for the viewer |
| S6 | GET | `/api/scans/?unfiled=true` | Current user's unfiled scans (inbox) |

### Tasks (K)

| # | Method | Path | Description |
|---|---|---|---|
| K1 | GET | `/api/projects/{project_id}/tasks/` | Checklist / board (`status`, `assignee_id`, `work_role` filters) |
| K2 | POST | `/api/scans/{scan_id}/tasks/` | Generate tasks from the scan's issues and auto-assign by `role_rules` (dedup by fingerprint) |
| K3 | PATCH | `/api/tasks/{task_id}/` | Update `status` (`todo`/`in_progress`/`in_review`/`done`), priority, due date |
| K4 | POST | `/api/tasks/{task_id}/assign/` | Reassign directly (owner/admin); logged in `task_assignments` |
| K5 | POST | `/api/tasks/{task_id}/transfer-requests/` | Ask a teammate to take or swap a task (`swap_task_id` optional) |
| K6 | POST | `/api/transfer-requests/{request_id}/{accept\|reject}/` | Respond to a transfer or swap request |

Auto-assignment (K2): among team members whose `work_role` matches `role_rules[issue.category]`,
pick the one with the fewest open tasks (`todo` + `in_progress`); ties go to the earliest `joined_at`.

Rules the code follows (C-03 – C-10), open to change by the team:

- Tasks are made for **filed** scans only. A filed scan gets them automatically when it is `done` (`scan_completed`);
  an unfiled scan gets them by calling K2 after it is filed (P5).
- One task per issue. An issue whose `fingerprint` (rule + page) already has a task in the project reuses it, so
  re-scans and repeated K2 calls make no duplicates. A `done` task found again by a later scan goes back to `todo`.
- Open tasks are counted across all projects of the team. A category without its own `role_rules` row uses `other`.
  When nobody in the team has the needed `work_role`, the task stays unassigned.
- Initial priority from the issue severity: critical / serious → `high`, moderate → `normal`, minor → `low`.
- K3 (status, priority, due date) is open to anyone who can open the project; `completed_at` is set when the status
  becomes `done` and cleared when it leaves `done`. The assignee changes only through K4 / K6.
- K5: only the current assignee asks, to a member of the same team; one pending request per task. K6: only the asked
  member answers. Every change of assignee is a `task_assignments` row (`auto` / `manual` / `transfer` / `swap`), and
  pending requests on a task are cancelled when its assignee changes another way.

### Comments (C)

| # | Method | Path | Description |
|---|---|---|---|
| C1 | GET | `/api/scans/{scan_id}/comments/` | List comments (`issue_id`, `task_id`, `resolved` filters) |
| C2 | POST | `/api/scans/{scan_id}/comments/` | Create comment (free pin `pin_x`/`pin_y`, or on an issue / task; `@mentions` parsed into `comment_mentions`) |
| C3 | PATCH | `/api/comments/{comment_id}/` | Edit comment |
| C4 | DELETE | `/api/comments/{comment_id}/` | Delete comment (replies are deleted with it) |
| C5 | POST | `/api/comments/{comment_id}/resolve/` | Resolve / reopen a thread |

- Same access as the scan (B's `can_access_scan`). Only the author edits or deletes a comment.
- A thread is a first comment plus its replies. Replies have no pin and stay on the thread's issue / task; a reply to a
  reply joins the same thread. C5 works on the first comment and resolves / reopens the whole thread
  (`{"resolved": false}` reopens); C1's `resolved` filter returns whole threads.
- Pins: `pin_x` and `pin_y` together, inside `viewport_width` × `page_height` of the scan.
- `@name` mentions: matched against the names of the people who can open the project (only the owner on an unfiled
  scan); the longest name wins (`@민준호` is not `@민준`), and a following particle is fine (`@서연님`). Same-name
  members are all mentioned.
- Notifications (via A's `notify()`, after commit, never to the person acting): `assigned` to a new assignee,
  `transfer_request` to the asked member, `mention` to newly mentioned people.
- C reads A's tables only through `backend/tasks/team.py`.

### Notifications (N) — planned

| # | Method | Path | Description |
|---|---|---|---|
| N1 | GET | `/api/notifications/` | Current user's notifications (`unread` filter). Types: `mention`, `resolved`, `shared`, `assigned`, `transfer_request` |
| N2 | POST | `/api/notifications/read/` | Mark notifications as read |

Full field-level spec lives in the team Notion page.

## Notes

- `SECRET_KEY` in `config/settings.py` is the generated dev key. Do not use it in production.
- `docs/db/schema.sql` targets MySQL 8 and is the reference design. Django models and migrations are not written yet; once they are, they become the source of truth and the SQL file should be regenerated from them.
- The schema uses its own `users` table. Decide before writing models whether to map it to Django's auth user (`AUTH_USER_MODEL`) or keep it separate.
- Not in scope yet: scan worker (Playwright + axe-core), AI explanations.
