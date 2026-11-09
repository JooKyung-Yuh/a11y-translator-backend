# Database schema (v2)

| File | Use |
|---|---|
| `schema.sql` | Real database. One file creates the `a11y` database, 22 tables, keys, constraints, delete rules and seed data. **Drops `a11y` first.** |
| `erdcloud.sql` | ERDCloud import only. Same tables, columns and foreign keys, in ERDCloud's export format (no delete rules, UNIQUE, CHECK or indexes). |
| `erd.png` | Layout of the ERD by area. Non-key columns are collapsed; "who did it" links to `users` are shown as `→ users` instead of lines. |

![ERD](erd.png)

## Run locally (macOS, Docker)

```bash
docker run -d --name a11y-db -e MYSQL_ROOT_PASSWORD=pw -p 3306:3306 mysql:8.4 \
  --character-set-server=utf8mb4 --collation-server=utf8mb4_unicode_ci
until docker exec a11y-db mysqladmin ping -uroot -ppw --silent; do sleep 2; done
docker exec -i a11y-db mysql -uroot -ppw --default-character-set=utf8mb4 < docs/db/schema.sql
```

Check: 22 tables and 51 foreign keys.

```bash
docker exec a11y-db mysql -uroot -ppw -N -e "
  SELECT COUNT(*) FROM information_schema.TABLES WHERE TABLE_SCHEMA='a11y';
  SELECT COUNT(*) FROM information_schema.REFERENTIAL_CONSTRAINTS WHERE CONSTRAINT_SCHEMA='a11y';"
```

## Relationships

| Link | Kind | How |
|---|---|---|
| user ↔ team | M:N | `team_members` (junction, PK `team_id, user_id`) |
| team → project | 1:N | `projects.team_id` |
| user ↔ project (guest) | M:N | `project_members` (outside guests only) |
| project → version / page | 1:N | `project_versions.project_id`, `project_pages.project_id` |
| version × page → scan | N:1 each | `scans.version_id`, `scans.page_id` (both NULL while unfiled) |
| scan → issue → element / suggestion | 1:N | `issues.scan_id`, `issue_elements.issue_id`, `issue_suggestions.issue_id` |
| issue → task | 0..1 : 0..1 | `tasks.source_issue_id` + `tasks.issue_fingerprint` |
| task → assignment history / transfer request | 1:N | `task_assignments.task_id`, `task_transfer_requests.task_id` |
| comment ↔ mentioned user | M:N | `comment_mentions` |
| user ↔ favorite user | M:N (self) | `user_favorites` |

## Delete rules

| Rule | Applies to | Example |
|---|---|---|
| `CASCADE` (33) | Ownership | Deleting a project deletes its versions, pages, scans, issues, tasks and comments |
| `SET NULL` (10) | Optional "who" links | Deleting an assignee leaves the task unassigned |
| Restrict (8) | Records that must keep their author | A user who created a team or project, or wrote a comment, cannot be hard-deleted |

Because of the restrict rules, account deletion should be a soft delete (open decision).

## Rules enforced in the database

- UNIQUE: user email; `(provider, provider_user_id)`; invitation token; `(project_id, version_no)`; `(project_id, url)`; `(scan_id, issue_no)`; `(issue_id, role)` on suggestions; `(project_id, issue_fingerprint)` on tasks.
- CHECK: allowed values for team permission/work roles, guest role, invitation status, scan status, issue severity, task status and priority, assignment method, transfer status, notification type.

## Rules enforced in the application

MySQL cannot put CHECK constraints on columns used by cascading foreign keys, so these live in the service layer:

- `scans.version_id` and `scans.page_id` are both NULL or both set, and point to the same project.
- `notifications`: exactly one target column is set, matching `type` (`mention` → `comment_id`, `resolved`/`assigned` → `task_id`, `shared` → `scan_id`, `transfer_request` → `request_id`).
- `comments.issue_id` / `task_id` belong to the same scan or project as `comments.scan_id`.
- `tasks.assignee_id` is a member of the project's team.
