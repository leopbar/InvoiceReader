# ADR-0011: Self-hosted Postgres, login, and document files in Docker

## Status
Accepted. Supersedes ADR-0007 and ADR-0008.

## Context
Supabase provided three things: the database, the login (Supabase Auth), and
the storage of the original documents (ADR-0007, ADR-0008). By December 2026:

- The project's address no longer resolved in DNS. Free Supabase projects are
  paused after a week of low activity, and a paused project takes the whole
  application down with it.
- Row Level Security was enabled with `USING (true)` policies on every table,
  including `user_roles`, while the public anon key shipped in the site's
  JavaScript. The database layer was therefore not a second line of defense;
  it was a second way in.
- The VPS already runs the backend and the frontend in Docker (ADR-0010).

## Decision
Run everything on the same Docker Compose project and remove Supabase:

- **Database**: the official `postgres:18-alpine` image with a named volume
  (`pgdata`). Only the containers reach it; `docker-compose.dev.yml` opens a
  port on `127.0.0.1` for development. The backend talks to it with psycopg 3
  and plain SQL. There is no ORM: the queries are few and simple.
- **Schema**: numbered SQL files in `backend/migrations`, applied by
  `python -m backend.migrate` before the API starts. All pending files run in
  one transaction, so a failed migration changes nothing.
- **Login**: `users` and `sessions` tables. Passwords are bcrypt hashes, the
  format Supabase uses, so imported users keep their passwords. Signing in
  returns a random token; the database keeps only its SHA-256. A session ends
  on sign-out, when the user is deleted, or after 7 days without use. Ten wrong
  passwords for one email from one address pause sign-in for 15 minutes.
- **Roles**: `verify_token` and `verify_admin` keep the meaning they had in
  ADR-0008. The role is read from the database on every request, so a change
  applies immediately.
- **Files**: a second volume (`documents`), one folder per document. The
  browser opens them through links signed with HMAC that expire after an hour,
  because an `<img>` tag cannot send the login header.
- **Backups**: a `backup` service writes a daily dump and an archive of the
  files to `./backups`. `scripts/restore.sh` puts one back in a single
  transaction.
- **Deploy**: the steps of ADR-0010 stay, with two additions. Settings and
  migrations are checked while the previous version is still running, and the
  deploy waits until the services are healthy, so a failure shows as a failed
  deploy.

The data was copied from the old Supabase project in December 2026, and that
project was then deleted. The import script is in the Git history (commit 2030260).

## Consequences

### Positive
- One `docker compose up` starts the whole system, and nothing outside the VPS
  (except the Anthropic API) can take it down.
- An invoice and its supplier, items, and addresses are saved in one
  transaction. Before, each table was a separate HTTP call, and a failure
  half-way left an incomplete invoice.
- Checking a login is one local query instead of one or two calls to Supabase.
- The database has no public address and no public key.

### Negative / trade-offs
- Backups, updates, and disk space are now our job. The backups are on the same
  disk as the data, so they need a copy elsewhere to survive the loss of the VPS.
- There is no "forgot my password" email. An admin creates users, and
  `backend/create_admin.py` recovers the admin's own access.
- Sessions are kept on the server, unlike in ADR-0008. This is what makes
  sign-out and user removal immediate, and one database serves both API workers.
- Every signed-in user still sees and can delete every invoice, as before.
  Restricting that needs an owner on each invoice.
- A major version upgrade of Postgres needs a dump and restore.

## Alternatives considered
- **Self-host the Supabase stack** — rejected: about a dozen containers to
  replace three features.
- **Postgres in Docker, but keep Supabase Auth and Storage** — rejected: the
  application would still stop when the Supabase project does.
- **Signed tokens (JWT) instead of a sessions table** — rejected: a JWT stays
  valid until it expires, so sign-out and user removal would need a server-side
  list anyway.
- **MinIO or another S3-compatible service for the files** — rejected: a folder
  on a volume is enough for one server, and it is part of the same backup.
