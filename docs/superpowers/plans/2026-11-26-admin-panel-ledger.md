# SDD ledger — plan: docs/superpowers/specs/2026-11-26-admin-panel-design.md

Environment ruling: the workspace had no git repository, so earlier work was tracked in this ledger. The user later supplied a GitHub remote (a previous repository, since replaced by the campusouls repository), so a local repository is being initialised for the push.

Spec is the binding authority. Pre-flight: no shared interfaces — the spec defines the route/template contract once; Task 2 consumes Task 1's route context names (`tab`, `query`, `rows`, `missing`, `data_error`, `reporting_date`, `error`).

Ruling: `find_defaulters(reporting_date, submitted_pairs)` keeps the spec signature; the date filter is applied in `fetch_submitted_pairs` SQL and the helper compares full (zone, region, division) paths — avoids duplicating date logic and keeps the helper pure — cost if wrong: a caller passing unfiltered pairs would over-report defaulters.
Ruling: tabs are server-rendered via `?tab=` links, not JavaScript — works without JS and is directly testable — cost if wrong: full page reload when switching tabs.
Ruling: a random fallback SECRET_KEY is set at import so the app boots without .env; admin now requires all three env values plus a non-placeholder password — cost if wrong: sessions invalidate on restart when SECRET_KEY is unset.
Ruling: stacked gap is `--space-2xs` (4 px), not zero, per "the gap should be small" — cost if wrong: user may want even tighter spacing.

Task 1: complete (backend auth + defaulters + CSV).
Task 2: complete (admin_login.html, admin.html, admin.css).
Task 3: complete (footer Admin link to `/admin/login`; stacked `.sheet` gap 4 px at 320/375/414/768/1024 px; no overflow, no console errors).
Task 4: complete (credentials generated into .env, .env.example + README updated; live DB round-trip: INSERT → admin list → search → CSV → defaulters exclusion, temp row removed; browser login → Reports → Defaulters 97 rows).

Fresh review outcome: no Critical findings. Fixed all actionable items:
- CSV export now skips the internal `id` column, so 20 headers match 20 data columns.
- CSV cells beginning with `=`, `+`, `-` or `@` are apostrophe-prefixed to prevent formula evaluation.
- GET `/admin/login` and `require_admin()` both enforce `admin_available()`; placeholder passwords are rejected.
- Credential comparison encodes to UTF-8 bytes, so non-ASCII input returns 401 instead of 500.
- `LIKE` wildcards (`!`, `%`, `_`) are escaped with `ESCAPE '!'`.
- Database failures surface a clear admin alert / 503 instead of a false "no results" state.
- Reports subtitle no longer implies a date filter that the query does not apply.
- Footer Admin link targets `/admin/login` per spec.

Tests: `python -m unittest discover -s tests -v` → 28/28 pass at that stage. Review-driven tests were verified RED before fixes and GREEN after.

Docker follow-up: `Dockerfile`, `docker-compose.yml`, `.dockerignore`, `requirements.txt` and `README.md` updated for port 3003 with a Compose-managed MySQL 8 service and named volume. `docker compose config` verified (web 3003:3003, DB_HOST=db, health-gated startup); `docker compose build` completed successfully (`campussouls-web:latest`). Local repo initialised on `main` and pushed to the previous repository; root commit `0f2c839`.

Delete follow-up: user asked for admin deletion and then specified that confirmation must "pop up beautifully". Ruling: permanent hard delete only (no schema change), POST-only `/admin/reports/<int:id>/delete`, per-session CSRF token, shared `<dialog>` styled by `admin.css` and driven by `static/admin.js`; native `confirm()` is only a fallback for browsers without `showModal()`. Cost if wrong: deletion is irreversible, so the dialog states that clearly and a deleted division may reappear in Defaulters. Search is preserved via hidden `q`; success/error states are explicit. Five regression tests were written and watched RED before implementation, then GREEN; full suite `python -m unittest discover -s tests -v` → 33/33 pass. Browser verification: temporary row id 7 inserted, Delete opened a modal dialog (`modal: true`, action `/admin/reports/7/delete`, target `Weija`), confirmation removed the row, success banner appeared, no console errors, and SQL confirmed `TEMP_ROW_COUNT 0`.

Database-host follow-up: user reported `Unknown MySQL server host 'db'` again. Root cause confirmed as environmental, not application code: `db` is a Compose service name on `campussouls_default`; the failing Gunicorn process was running outside that network (no `campussouls` containers, network, or volume existed at investigation). Fix: started the complete stack with `docker compose up -d --build`; `db` resolved to `172.24.0.2`, `app.get_connection()` returned `1`, a live POST `/submit` returned `201 {"ok":true,"id":2}`, and both containers are healthy/up on 3003. Test rows were removed from the Compose database. README now warns against standalone `docker run` with `DB_HOST=db` and gives `docker compose ps` as the check. Full suite remained 33/33 OK; HTTP smoke checks: form 200, login 200, admin 200.

Submit progress follow-up: user asked for a progress bar while data is submitted. Classification: bounded (existing form flow). Chosen design: honest indeterminate bar, no fake percentage. Added `#submitProgress` markup above the form actions, styled a shimmering sky-to-red fill with reduced-motion fallback, and toggled visibility inside `setLoading()` so it appears for the whole `/submit` fetch and hides in `finally` on every outcome. Button spinner and disabled states remain. One markup test was verified RED before implementation and GREEN after. Browser verification with a delayed `/submit`: bar `hidden=false`, `display=block`, 6 px track, `animationName=submit-progress-sweep`; after success `hidden=true`, `display=none`, no console errors. Full suite `python -m unittest discover -s tests -v` → 34/34 OK. The local dev server was restarted so its stale DB config now uses `DB_NAME=campusouls`; the temporary browser submission row was removed.

Dokploy follow-up: user confirmed deployment is on Dokploy and wants the external MySQL from `.env`, port `19944`. Root cause of persistent `Unknown MySQL server host 'db'`: `docker-compose.yml` hardcoded `DB_HOST: db` and `DB_PORT: 3306`, overriding copied `.env` values. First attempt introduced `COMPOSE_DB_HOST`/`COMPOSE_DB_PORT`, but the Dokploy environment only had `DB_HOST`/`DB_PORT`, so the app still resolved `db`. Corrected the contract: Compose now uses `DB_HOST: ${DB_HOST:-db}` and `DB_PORT: ${DB_PORT:-3306}`, so the values already in `.env` are used. Verified `docker compose config` with the real `.env`: `DB_HOST` is set and `DB_PORT=19944`; with `DB_HOST=db`/`DB_PORT=3306` it falls back to the bundled service. `.env.example` and README now document the direct `DB_HOST`/`DB_PORT` contract. No secrets were printed or committed.

Campus-removal follow-up: user asked to remove Campus from the system and approved keeping existing DB data. Classification: bounded. Removed Campus from `templates/index.html`, the client field/validation/total lists, server `INTEGER_FIELDS`/`OPTIONAL_INTEGER_FIELDS`, admin in-person total, `REPORT_COLUMNS`, CSV headers, and the unused dot style. `campus_male`/`campus_female` columns remain in MySQL; `INSERT_SQL` now writes literal `0, 0` for them, and payloads containing legacy campus keys are ignored rather than rejected. Tests added and watched RED: no Campus in rendered HTML, campus keys absent from cleaned values, CSV has 18 columns without campus, admin in-person total excludes a 100/100 campus fixture, and `INSERT_SQL` placeholder count matches the payload. A live POST then caught a real placeholder mismatch (`Not all parameters were used`); fixed and covered by the new placeholder test. Browser verification: no Campus text/input/subtotal, progress still `0 / 12`. Live POST returned `201`, DB row had `campus_male=0, campus_female=0`, test row deleted. Full suite: 39/39 OK.

## Field simplification follow-up (2026-11-27)

User asked to remove Number of Church Locations, Adults (Male/Female), YPF (Male/Female) and Youths (Male/Female); keep Children (Boys/Girls) and restore Campus as Brothers/Sisters. Decisions: remove categories entirely, Campus optional with renamed DB columns, online fields unchanged, ALTER TABLE in place. Classification: architectural; spec at docs/superpowers/specs/2026-11-27-attendance-fields-simplification-design.md and plan at docs/superpowers/plans/2026-11-27-attendance-fields-simplification.md, both reviewed and approved.

Ruling: progressCount initial value is hardcoded in templates/index.html (JS only updates it on load) - changed 0 / 12 to 0 / 7 - cost: none, JS overwrites at runtime.

Implementation followed RED -> GREEN per task: canonical field constants + generated INSERT; idempotent migration dropping seven columns and renaming campus_male/female to campus_brothers/sisters; form/CSS/JS simplification; admin table and CSV updated to 13 headers. Migration applied to the live campusouls DB: 14 columns, 0 rows, no data loss. Full suite: 45/45 OK. Live POST returned 201 with campus_brothers=2, campus_sisters=3, reporting_date 2026-11-29; test row deleted, 0 rows remain. Browser verification at 8080: Campus Brothers/Sisters and subtotal present, no removed field names, exclusion note gone, progress 4 / 7 after filling four required fields, in-person 8 / online 4 / grand 12, no console errors, no overflow.

Branch: attendance-fields-simplification (not merged at time of writing).

## Institution name field follow-up (2026-11-27)

User asked for a text box "Name of Institution" (e.g. Alpha University) that rejects symbols and numbers, then asked for Children and Campus to be optional, the heading "Church attendance" to become "Membership", and no UI inscription stating that fields are optional. Decisions: required, trimmed, ASCII letters and spaces only, max 150; blank Children/Campus/Campus become 0; progress 0 / 6; institution shown in admin table, CSV and search. Spec docs/superpowers/specs/2026-11-27-institution-name-field-design.md and plan docs/superpowers/plans/2026-11-27-institution-name-field.md were written and revised per user feedback.

Ruling: TEXT_FIELDS introduced instead of adding institution_name to SELECT_FIELDS because validate() maps SELECT_FIELDS from a fixed zone/region/division dict; behavior identical - cost: one extra constant.
Ruling: live ALTER TABLE appends institution_name after the last column rather than after division; all queries name columns explicitly - cost: physical order differs from CREATE_TABLE_SQL.

Implementation: canonical ALL_FIELDS drives generated INSERT; validate() rejects digits/symbols, empty and over-length institution values server-side; idempotent ADD COLUMN migration applied live (column verified); form input placed after Division with pattern and maxlength; helper copy no longer mentions optional fields; JS progress and optional list updated; admin table, CSV (14 headers) and search updated. Full suite: 52/52 OK. Live POST returned 201 with institution_name stored as "Alpha University" and blank Children/Campus stored as 0; test row deleted, 0 rows remain. Browser verification at 8080: field visible after Division, pattern rejects "Alpha2", Membership heading, no "optional"/"may be left blank" text, 0 / 6 progress, no console errors, no overflow.

## Church workers split and review follow-up (2026-11-27)

User asked for "Church workers" to be split into Brothers and Sisters. Replaced total_workers with workers_brothers and workers_sisters across validation, DB, form, admin, CSV and JS; both required. Progress is now 0 / 7. Idempotent migration adds both columns and drops total_workers (live table had 0 rows). Full suite: 54/54 OK. Live POST 201 stored workers_brothers=2, workers_sisters=3, institution trimmed, blank children/campus as 0; test row deleted, 0 rows remain. Browser at 8080: both labelled fields present, old field gone, 0 / 7, no console errors or overflow.

Review of the institution field change found one Important issue: the input wrapper omitted data-field, so inline errors never rendered. Fixed and verified RED?GREEN (commit c7281f2). Deferred minors: stale progress while typing the text field, admin search placeholder copy, and two indirect test gaps.

## Progress bar wiring fix (2026-11-27)

User reported the form completion counter did not tally as they moved between fields. Reproduction in the browser showed zone 1/7 and region 2/7 advancing, but division and the new institution text field leaving the counter at 2/7 until a number field was touched, then jumping to catch up. Root cause: incomplete event wiring, not the counting logic - divisionSelect had no change listener and the global input listener only handled type="number". Fix: added a divisionSelect change listener that calls refreshLiveUi, and broadened the input listener to include type="text". Regression tests added in tests/test_progress.py (RED before, GREEN after). Replayed the same browser sequence: 0,1,2,3,4,5,6,7 out of 7 with no jumps; optional Children input left 7/7 unchanged; clearing Institution decremented to 6/7 with bar value 0.857. Full suite: 57/57 OK.

## Admin table field visibility fix (2026-11-27)

User reported the admin panel did not show all report fields. Evidence from a rendered page with distinct values showed only Zone, Region, Division, Institution, Date, In person, Online, Grand total, Submitted and Actions; the nine underlying count fields were fetched in REPORT_COLUMNS and exported in CSV but never rendered. Root cause: the admin template displayed only derived totals. Fix: added Pastors, Workers brothers, Workers sisters, Campus brothers, Campus sisters, Children boys, Children girls, Online male and Online female columns (each with a data-label so mobile cards keep working), while retaining the derived totals. Regression test added (RED before, GREEN after). Replayed the evidence script: all nine values now visible. Full suite: 58/58 OK.

## Admin mobile viewport fix (2026-11-30)

User asked that the admin panel be mobile compatible with no page overlap. Browser measurement of the real rendered admin templates at 320px (305px layout viewport once the scrollbar is excluded) showed document/body scroll width 311px vs 305px: the non-wrapping .admin-topbar flex row had a 267px min-content width plus 32px padding, forcing the .admin-shell grid track to 299px inside a 281px page, so the header, tabs and panel all overflowed the screen by 6px. The Defaulters tab also produced unlabelled stacked cards because its cells had no data-label attributes. Fix: at <=40rem allow the topbar to wrap, right-align the sign-out form, allow the identity and search to shrink, and add data-label to every Defaulters cell. Evidence: 320/375 previews of reports, defaulters and login had scrollWidth == clientWidth and zero overflowing elements, 38/38 report cells and 12/12 defaulter cells labelled, 44px buttons, no app console errors; desktop preview stayed table/nowrap with no overflow. Full suite: 60/60 OK.
