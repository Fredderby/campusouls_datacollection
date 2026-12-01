# Sunday Attendance Report

A simple Flask app for collecting weekly church attendance and workforce statistics.
The zone → region → division dropdowns are driven by `zones.py`; MySQL credentials are
read from `.env`.

## Run locally

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python app.py
```

Open <http://127.0.0.1:8080> (the app reads `PORT` from `.env`; it defaults to 8080).

The `attendance_reports` table is created automatically on startup. Any pre-existing
legacy `submissions` table is left untouched. If the database is unreachable, the app
still starts and shows a friendly message when a report is submitted.

## Docker (port 8080)

```powershell
docker compose up --build
```

Open <http://127.0.0.1:8080>. Compose starts MySQL 8 and the Flask app together:

- `db` uses `DB_NAME`, `DB_USER` and `DB_PASSWORD` from `.env`, stores data in the
  `db_data` volume, and is health-checked before the app starts.
- `web` runs Gunicorn on container port 8080. `docker-compose.override.yml` publishes
  it on host port 8080 for local use (`WEB_PORT` changes the host port).
- `MYSQL_ROOT_PASSWORD` is optional; Compose defaults it to `campussouls_root_password`.

`.dockerignore` keeps `.env` out of the image — credentials reach the container only
through Compose. To stop and keep the data: `docker compose down`. To wipe the database
as well: `docker compose down -v`.

**Important:** do not run `campussouls-web` as a standalone `docker run` container with
`DB_HOST=db`. The name `db` is a Compose service on the private `campussouls_default` network;
outside Compose it cannot be resolved and submissions fail with
`Unknown MySQL server host 'db'`. Always start the stack from this folder with
`docker compose up --build`, then confirm both services are up with `docker compose ps`.

### Dokploy / external MySQL

Deploy as a **Docker Compose** service. The web service reads `DB_HOST` and
`DB_PORT` directly from the environment, so set them in the Dokploy environment
tab to your external MySQL values, for example:

```text
DB_HOST=your-mysql-host
DB_PORT=19944
```

Also set `DB_NAME`, `DB_USER`, `DB_PASSWORD`, `MYSQL_ROOT_PASSWORD`, `ADMIN_USER`,
`ADMIN_PASSWORD` and `SECRET_KEY` there. Dokploy writes these to `.env`, and the
`env_file` entry in `docker-compose.yml` loads them into the app.

To use the bundled Compose MySQL instead, set `DB_HOST=db` and `DB_PORT=3306`.

Dokploy runs `docker-compose.yml` without the local override, so nothing binds host
port 8080 and it cannot collide with other apps. In the Dokploy **Domains** tab,
point the domain at the `web` service and container port **8080**. Do not add a host
port mapping; Dokploy's proxy reaches the container directly.

## Configuration

Copy `.env.example` to `.env` and fill in your MySQL details. `.env` is gitignored —
never commit real credentials.

For the admin area also set `SECRET_KEY` (a long random string), `ADMIN_USER` and
`ADMIN_PASSWORD`. If any of the three is missing — or the password is still the
`.env.example` placeholder — admin login stays locked with a setup message. The small
**Admin** link under the form opens `/admin/login`.

## Admin area

After signing in, `/admin` has two tabs:

- **Reports** — newest-first submitted reports, searchable by zone/region/division,
  with a CSV export of the current filtered view. Each row has a **Delete** button
  that opens a styled confirmation dialog before permanently removing that report.
  The active search is preserved after deletion.
- **Defaulters** — every division in `zones.py` with no submission for Sunday,
  29 November 2026.

Submissions cannot be edited from the panel. Deletion is permanent and is protected
by a per-session CSRF token; a deleted division reappears in Defaulters if it has no
other submission for the reporting date.

## Files

- `app.py` — routes, validation, and database access
- `templates/index.html` — the form
- `static/styles.css` — styling
- `static/app.js` — cascading dropdowns, live totals, validation
- `zones.py` — hierarchy dictionary (source of truth for dropdowns)
- `templates/admin_login.html`, `templates/admin.html` — admin login and report tables
- `static/admin.css` — admin-only styling
- `static/admin.js` — delete confirmation dialog behaviour
- `Dockerfile`, `docker-compose.yml`, `.dockerignore` - container setup on port 8080
- `tests/` — validation and admin tests (`python -m unittest discover -s tests`)
