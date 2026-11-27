# Institution Name Field — Design Spec

Date: 2026-11-27
Status: awaiting user review

## Goal

Collect the **Name of Institution** (e.g. "Alpha University") on the Sunday
attendance form, reject digits and symbols, and carry the value through the
database, admin table and CSV export.

## Decisions confirmed with the user

- The field is **required**, placed in the Location section **after Division**.
- Accepted characters: **ASCII letters A–Z / a–z and spaces only**. The value is
  trimmed before validation. Digits and every symbol (including `.` `,` `'` `-`)
  are rejected. Maximum length is **150 characters**.
- The value is stored in the database and shown in the admin table and CSV
  export. It is also included in the admin search.
- **Children (Boys/Girls) and Campus (Brothers/Sisters) are optional**: blank
  values are stored as 0. They keep their subtotal rows but no longer carry a
  required indicator.
- The section heading "Church attendance" is renamed to **"Membership"**.
- **No visible inscription may state that any field is optional.** The word
  "optional" and phrases like "may be left blank" must not appear in the rendered
  form. Blank fields still default to zero; the UI simply does not advertise it.
- Server-side validation is authoritative; browser constraints are fast feedback.

## Data model

Add one column to `attendance_reports`, immediately after `division`:

| Column | Type | Notes |
| --- | --- | --- |
| `institution_name` | `VARCHAR(150) NOT NULL` | trimmed, letters and spaces only, max 150 |

Children and Campus columns stay `INT NOT NULL`; blank submissions are written
as `0` by `validate()`, exactly as for the existing optional Online fields. No
column-type change is required for making them optional.

`CREATE_TABLE_SQL` is updated for fresh installations. `init_db()` keeps its
log-and-continue behaviour and gains an idempotent step: inspect
`information_schema.COLUMNS` (already done today) and, only when
`institution_name` is absent, execute
`ALTER TABLE attendance_reports ADD COLUMN institution_name VARCHAR(150) NOT NULL DEFAULT ''`.
The live table has 0 rows, so no existing data is affected; the DEFAULT keeps
the migration safe if rows appear later. All inserts supply the column explicitly.

## Validation (`app.py`)

- Introduce a text-field concept alongside the existing `SELECT_FIELDS`:
  `institution_name` joins `SELECT_FIELDS` in `ALL_FIELDS`, so the generated
  `INSERT_SQL` and placeholder count pick it up automatically.
- `validate()` keeps hierarchy validation and integer handling unchanged, except
  that `children_boys` and `children_girls` join `campus_brothers`,
  `campus_sisters`, `online_male` and `online_female` in
  `OPTIONAL_INTEGER_FIELDS` (blank → 0). Add a dedicated check for
  `institution_name`:
  - reject missing, empty or whitespace-only values ("This field is required.");
  - reject values longer than 150 characters after trimming;
  - reject anything not matching `^[A-Za-z ]+$` after trimming;
  - store the trimmed value in `clean_values`;
  - return a field-keyed error under `institution_name` on any failure.
- Unknown-extra rejection and legacy `campus_male` / `campus_female` handling
  stay exactly as they are.

## Form and client logic

- `templates/index.html`: add a text input in the Location section after the
  Division field — label "Name of Institution", `placeholder="e.g. Alpha
  University"`, `required`, `maxlength="150"`, `pattern="[A-Za-z ]+"`,
  `name="institution_name"`, with the standard `data-field`, `aria-describedby`
  and `.error-text` markup.
- `static/app.js`: add `institution_name` to the text/required field lists so
  inline validation and the progress counter include it. Move `children_boys`
  and `children_girls` into the optional list alongside Campus and Online.
  Progress becomes **0 / 6** (zone, region, division, institution_name,
  total_pastors, total_workers). Initial server-rendered markup must also read
  `0 / 6`.
- Change the stage heading "Church attendance" to "Membership"; keep the stage
  number and `aria-labelledby` wiring.
- Rewrite helper copy so it never marks fields as optional: the rail note
  becomes "Use 0 where the count is zero." and the Membership stage paragraph
  becomes "Membership counts for {{ reporting_date }}. Use 0 where applicable."
  No "(optional)" badges or required markers are added to Children, Campus or
  Online inputs, and no other text states that a field is optional.
- Attendance totals, cascading selects, submit progress bar and reset behaviour
  are unchanged. Inline error copy matches the server rule.

## Admin and CSV

- `REPORT_COLUMNS`: insert `institution_name` after `division`.
- `CSV_HEADERS`: insert `institution_name` after `division` (14 headers total;
  `REPORT_COLUMNS[1:]` still supplies exactly 14 data cells).
- `templates/admin.html`: add an Institution column and include `institution_name`
  in the existing `?q=` LIKE search alongside zone/region/division.
- CSV formula escaping, search wildcard escaping, CSRF-protected deletion and
  the Defaulters tab are unchanged.

## Tests

Following the repository's RED → GREEN practice:

1. `validate()` accepts "Alpha University" and returns the trimmed value.
2. `validate()` rejects digits, symbols (including `.` `,` `'` `-`), empty /
   whitespace-only input, and values over 150 characters, all keyed by
   `institution_name`.
3. Rendered form contains the labelled input with `pattern="[A-Za-z ]+"`,
   `maxlength="150"` and progress `0 / 6`; it has the "Membership" heading, no
   "Church attendance" text, and no "optional" / "may be left blank" inscription.
4. Children and Campus values may be blank and default to zero; the remaining
   required fields are still enforced.
5. `INSERT_SQL` placeholder count equals `len(ALL_FIELDS) + 1` with the new field.
6. Migration adds `institution_name` when missing and issues no ALTER when
   present (mocked connection, no live writes during tests).
7. CSV headers/data columns are 14 and include the institution value; admin
   reports page shows it and search matches it.

## Verification

1. Full suite: `python -m unittest discover -s tests -v` → all green.
2. Apply the migration to the live DB and confirm `SHOW COLUMNS FROM
   attendance_reports` contains `institution_name`.
3. Live `POST /submit` with `institution_name="Alpha University"` returns 201,
   stores the trimmed value, then the temporary row is deleted.
4. Browser check at `http://127.0.0.1:8080/`: field present after Division,
   digits/symbols rejected client-side, `0 / 6` progress, "Membership" heading,
   no console errors and no horizontal overflow.
5. Spec, plan and ledger updated and committed.

## Out of scope

- Allowing non-ASCII letters, hyphen or apostrophe in institution names.
- Editing/submissions history, duplicate-institution detection or a lookup table.
- Changing reporting date, other fields, authentication, Docker/port config or
  database credentials.
