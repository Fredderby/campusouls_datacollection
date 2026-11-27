# Attendance Fields Simplification — Design Spec

Date: 2026-11-27
Status: awaiting user review

## Goal

Simplify the Sunday attendance form and its `attendance_reports` table to a smaller,
explicit set of counts: remove the Church-locations, Adults, YPF and Youth fields,
bring Campus back as **Brothers / Sisters**, and keep Children as **Boys / Girls**.
The application code, form, admin panel, CSV export and live MySQL schema must all
agree on the resulting shape.

## Decisions confirmed with the user

- **Removed entirely** (form, validation, admin, CSV and DB): `total_locations`,
  `adults_male`, `adults_female`, `youths_male`, `youths_female`, `ypf_male`,
  `ypf_female`.
- **Campus returns** as `campus_brothers` and `campus_sisters`, replacing the legacy
  ignored `campus_male` / `campus_female` columns. The existing "Campus workers and
  leaders are excluded from this form" note is removed because it is now contradictory.
- **Children stay** as `children_boys` and `children_girls`.
- **Required**: zone, region, division, `total_pastors`, `total_workers`,
  `children_boys`, `children_girls` (progress display becomes `0 / 7`).
- **Optional** (blank = 0): `campus_brothers`, `campus_sisters`, `online_male`,
  `online_female`. Online fields stay unchanged.
- **Live schema**: ALTER TABLE in place. The live table has 0 rows, so no data loss.
- Approach: one canonical field list in `app.py`, with `INSERT_SQL` generated from it
  and an idempotent migration inside `init_db()`.

## Data model

Final `attendance_reports` columns, in order:

| Column | Type | Notes |
| --- | --- | --- |
| `id` | INT AUTO_INCREMENT PK | unchanged |
| `zone`, `region`, `division` | VARCHAR(120) NOT NULL | unchanged, validated against `zones.py` |
| `total_pastors` | INT NOT NULL | required |
| `total_workers` | INT NOT NULL | required |
| `campus_brothers` | INT NOT NULL DEFAULT 0 | renamed from `campus_male`, optional |
| `campus_sisters` | INT NOT NULL DEFAULT 0 | renamed from `campus_female`, optional |
| `children_boys` | INT NOT NULL | required |
| `children_girls` | INT NOT NULL | required |
| `online_male` | INT NOT NULL DEFAULT 0 | unchanged, optional |
| `online_female` | INT NOT NULL DEFAULT 0 | unchanged, optional |
| `reporting_date` | DATE NOT NULL | server-set, fixed `2026-11-29` |
| `submitted_at` | DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP | unchanged |

`CREATE_TABLE_SQL` is updated to this shape for fresh installations. The legacy
`submissions` table remains untouched, as documented in the existing design spec.

### Migration

`init_db()` keeps its "never hard-fail startup" behaviour and gains an idempotent
migration step after `CREATE TABLE IF NOT EXISTS`:

1. Read `information_schema.COLUMNS` for `attendance_reports` (already done today for
   the `total_online` migration).
2. For each removed column, issue `ALTER TABLE attendance_reports DROP COLUMN ...`
   only when present.
3. Rename `campus_male` → `campus_brothers` and `campus_female` → `campus_sisters`
   with `CHANGE COLUMN ... INT NOT NULL DEFAULT 0` only when the old name exists and
   the new name does not.
4. Keep the existing `total_online` and `online_male` / `online_female` handling.
5. Commit once; log a warning and continue if any statement fails.

The migration is applied to the live `campusouls` database by running
`python -c "import app; app.init_db()"`, then verified with `SHOW COLUMNS FROM attendance_reports`.

## Application changes

### `app.py`

- `INTEGER_FIELDS` becomes: `total_pastors`, `total_workers`, `campus_brothers`,
  `campus_sisters`, `children_boys`, `children_girls`, `online_male`, `online_female`.
- `OPTIONAL_INTEGER_FIELDS` becomes: `campus_brothers`, `campus_sisters`,
  `online_male`, `online_female`; blank values default to `0`.
- `SELECT_FIELDS` stays `("zone", "region", "division")`;
  `ALL_FIELDS = SELECT_FIELDS + INTEGER_FIELDS`.
- `LEGACY_IGNORED_FIELDS` keeps `campus_male` / `campus_female` so stale clients are
  ignored rather than rejected. Removed keys (`total_locations`, `adults_*`,
  `youths_*`, `ypf_*`) are unknown extras and are rejected as today.
- `INSERT_SQL` is generated from `ALL_FIELDS` plus `reporting_date`, so the number of
  `%s` placeholders cannot drift from the values list.
- `validate()` logic is unchanged; it is driven entirely by the constants above.
- Server-side validation stays authoritative; hierarchy checks stay unchanged.

### `templates/index.html` and `static/styles.css`

- Workforce section: remove the "Number of church Locations" input; keep Pastors and
  Workers.
- Attendance grid: remove the Adults, Youths and YPF rows. Keep the Children row
  (Boys / Girls) and add a Campus row (Brothers / Sisters) using the existing
  `.grid-row` / `data-subtotal` pattern.
- Remove the `<p class="form-note">` exclusion note added earlier and delete the now
  unused `.form-note` CSS rule.
- Update explanatory copy to "Campus and Online are optional. Use 0 where the count
  is zero." wherever the old "YPF and Online" wording appears.

### `static/app.js`

- `INTEGER_FIELDS` / `OPTIONAL_FIELDS` / `CATEGORY_ROWS` are updated to the same set:
  `CATEGORY_ROWS` becomes Children (`children_boys` / `children_girls`) and Campus
  (`campus_brothers` / `campus_sisters`).
- `updateProgress()` derives its count from `SELECT_FIELDS + REQUIRED_INTEGER_FIELDS`,
  giving `0 / 7` on a fresh form.
- `updateTotals()` computes in-person as Children + Campus; online and grand total
  remain `online_male + online_female` and in-person + online.
- Cascading selects, inline errors, submission progress bar and reset behaviour are
  unchanged.

### Admin and CSV

- `REPORT_COLUMNS` becomes: `id`, `zone`, `region`, `division`, `reporting_date`,
  `submitted_at`, `total_pastors`, `total_workers`, `campus_brothers`,
  `campus_sisters`, `children_boys`, `children_girls`, `online_male`, `online_female`.
- `CSV_HEADERS` becomes the same list without `id`: `zone`, `region`, `division`,
  `reporting_date`, `submitted_at`, `pastors`, `workers`, `campus_brothers`,
  `campus_sisters`, `children_boys`, `children_girls`, `online_male`, `online_female`.
  The CSV body uses `REPORT_COLUMNS[1:]`, so 13 headers match 13 data cells.
- `templates/admin.html` in-person total becomes
  `children_boys + children_girls + campus_brothers + campus_sisters`; online and
  grand-total cells stay as today.
- Search, CSV formula neutralisation, CSRF-protected deletion and the Defaulters tab
  are unchanged.

## Tests

Update `tests/test_validation.py` and `tests/test_admin.py`, following the repository's
RED → GREEN practice:

1. Required-field enforcement over the new required list; `0 / 7` progress markup.
2. Optional Campus and Online values default to zero; non-numeric optional values
   are rejected.
3. Removed keys (`total_locations`, `adults_*`, `youths_*`, `ypf_*`) are rejected as
   unknown extras; legacy `campus_male` / `campus_female` payload keys are ignored.
4. Rendered form has no removed field names or labels and does have Campus
   Brothers / Sisters inputs; the exclusion note is gone.
5. `INSERT_SQL` placeholder count equals `len(ALL_FIELDS) + 1`.
6. CSV headers match data columns with the new shape; admin in-person total includes
   Campus and excludes removed fields.
7. `init_db()` migration is safe when columns are already in the desired state and
   performs the drops/rename when the legacy shape is present (mocked connection, no
   writes to the live DB during tests).

## Verification

1. Full suite: `python -m unittest discover -s tests -v` → all green.
2. Apply migration to the live DB, then `SHOW COLUMNS FROM attendance_reports` matches
   the table above.
3. Live `POST /submit` with a valid payload returns `201`, inserts one row with the
   new columns and the fixed `reporting_date`; the temporary row is deleted after
   verification.
4. Browser check at `http://127.0.0.1:8080/`: no removed labels/fields, Campus row
   present, `0 / 7` progress, in-person/online/grand totals update correctly, no
   console errors and no horizontal overflow.
5. Documentation: new spec and plan under `docs/superpowers/`, and the ledger updated
   with the outcome.

## Out of scope

- Changing the reporting date or adding multi-date support.
- Adding new attendance categories beyond Campus Brothers/Sisters.
- Authentication, session, deletion or Defaulters behaviour changes.
- Changing the database host, credentials or port.
