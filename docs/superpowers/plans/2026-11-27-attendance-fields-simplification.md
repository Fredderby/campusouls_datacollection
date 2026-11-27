# Attendance Fields Simplification Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Remove the Church-locations, Adults, YPF and Youth fields from the form and `attendance_reports` schema, restore Campus as Brothers/Sisters, and keep Children as Boys/Girls across app, admin, CSV and DB.

**Architecture:** One canonical field tuple set in `app.py` drives validation, the generated `INSERT_SQL`, admin columns and CSV headers. An idempotent migration in `init_db()` reshapes the live MySQL table. The form/JS consume the same field names; tests pin each contract with RED → GREEN before implementation.

**Tech Stack:** Python 3.12, Flask, mysql-connector-python, python-dotenv, vanilla HTML/CSS/JS, unittest.

**Spec:** `docs/superpowers/specs/2026-11-27-attendance-fields-simplification-design.md`

## Global Constraints

- Reporting date is server-set and fixed at `2026-11-29`; never accepted from the client.
- Required fields: `zone`, `region`, `division`, `total_pastors`, `total_workers`, `children_boys`, `children_girls` — progress reads `0 / 7`.
- Optional fields (blank → 0): `campus_brothers`, `campus_sisters`, `online_male`, `online_female`.
- Removed names must not appear in the form, validation output, admin, CSV or schema: `total_locations`, `adults_male`, `adults_female`, `youths_male`, `youths_female`, `ypf_male`, `ypf_female`.
- Legacy payload keys `campus_male` / `campus_female` are ignored, never rejected.
- Live DB is MySQL `campusouls` from `.env`; the table currently has 0 rows. Never commit or print credentials; `.env` is gitignored.
- Web port is `8080` everywhere (Flask default, Dockerfile, Compose).
- Test command: `python -m unittest discover -s tests -v`. Every task writes a failing test first, watches it fail, then implements the minimum to pass.

## Review Focus

- Stale clients posting removed keys must get a field-keyed 400, not a silent success — pinned in Task 1 (`test_removed_fields_are_rejected_as_unknown_extras`).
- Legacy `campus_male` / `campus_female` payload keys must be ignored so old clients keep working — pinned in Task 1 (`test_legacy_campus_keys_are_ignored`).
- Running the migration twice (or on an already-current schema) must issue no ALTERs — pinned in Task 2 (`test_migration_is_noop_when_schema_is_current`).
- A DB failure during migration must not prevent startup — pinned in Task 2 (`test_migration_failure_does_not_raise`).
- Formula-like text in the new Campus CSV cells must stay escaped — pinned in Task 4 (`test_export_neutralises_formula_like_text`, extended to a Campus cell).

---

### Task 1: Canonical field constants and generated INSERT

**Files:**
- Modify: `app.py:52-117`
- Test: `tests/test_validation.py`

**Interfaces:**
- Consumes: nothing new.
- Produces: `INTEGER_FIELDS = ("total_pastors", "total_workers", "campus_brothers", "campus_sisters", "children_boys", "children_girls", "online_male", "online_female")`; `OPTIONAL_INTEGER_FIELDS = ("campus_brothers", "campus_sisters", "online_male", "online_female")`; `ALL_FIELDS = SELECT_FIELDS + INTEGER_FIELDS`; `LEGACY_IGNORED_FIELDS = {"campus_male", "campus_female"}`; `INSERT_SQL` generated from `ALL_FIELDS + ("reporting_date",)`.

- [ ] **Step 1: Write the failing tests**
  In `tests/test_validation.py`: set `REQUIRED_INTEGERS = ("total_pastors", "total_workers", "children_boys", "children_girls")` and `OPTIONAL_INTEGERS = ("campus_brothers", "campus_sisters", "online_male", "online_female")`. Add:

```python
def test_removed_fields_are_rejected_as_unknown_extras(self):
    for name in ("total_locations", "adults_male", "youths_female", "ypf_male"):
        with self.subTest(field=name):
            _, errors = attendance_app.validate(dict(required_payload(), **{name: "1"}))
            self.assertIn(name, errors)

def test_legacy_campus_keys_are_ignored(self):
    payload = dict(required_payload(), campus_male="10", campus_female="20")
    values, errors = attendance_app.validate(payload)
    self.assertEqual(errors, {})
    self.assertNotIn("campus_male", values)
    self.assertNotIn("campus_female", values)
```
  Change `test_optional_field_still_rejects_non_numeric_input` to set `payload["campus_brothers"] = "twelve"` and assert `"campus_brothers" in errors`.

- [ ] **Step 2: Run the tests to verify they fail**
  Run: `python -m unittest discover -s tests -v`
  Expected: the new/updated validation tests fail; other suites still pass.

- [ ] **Step 3: Implement the canonical constants**
  Replace `INTEGER_FIELDS`, `OPTIONAL_INTEGER_FIELDS` and `LEGACY_IGNORED_FIELDS` with the values in Interfaces. Generate the INSERT:

```python
INSERT_COLUMNS = ALL_FIELDS + ("reporting_date",)
INSERT_SQL = """
INSERT INTO attendance_reports ({columns})
VALUES ({placeholders})
""".format(
    columns=", ".join(INSERT_COLUMNS),
    placeholders=", ".join(["%s"] * len(INSERT_COLUMNS)),
)
```
  Leave `validate()` logic unchanged; it already uses these constants.

- [ ] **Step 4: Run the tests to verify they pass**
  Run: `python -m unittest discover -s tests -v`
  Expected: all validation tests pass; `test_insert_sql_matches_the_payload_shape` still passes.

- [ ] **Step 5: Commit**
  `git add app.py tests/test_validation.py && git commit -m "feat: canonical attendance field constants and generated INSERT"`

---

### Task 2: Schema definition and idempotent migration

**Files:**
- Modify: `app.py:78-102` (`CREATE_TABLE_SQL`), `app.py:130-161` (`init_db`)
- Create: `tests/test_migration.py`

**Interfaces:**
- Consumes: `DB_CONFIG`, `get_connection()` (unchanged signatures).
- Produces: updated `CREATE_TABLE_SQL`; `init_db()` with the same no-argument signature, now also dropping removed columns and renaming campus columns.

- [ ] **Step 1: Write the failing migration tests**
  Create `tests/test_migration.py` with `patch.object(attendance_app, "get_connection")`, a `MagicMock` connection/cursor whose `fetchall()` returns `(column_name,)` rows, and:

```python
def test_migration_drops_removed_columns_and_renames_campus(self):
    # existing columns = legacy shape including total_locations, adults_*,
    # youths_*, ypf_*, campus_male, campus_female, online_*
    statements = [call.args[0] for call in cursor.execute.call_args_list]
    self.assertTrue(any("DROP COLUMN total_locations" in s for s in statements))
    self.assertTrue(any("CHANGE COLUMN campus_male campus_brothers" in s for s in statements))
    self.assertTrue(any("CHANGE COLUMN campus_female campus_sisters" in s for s in statements))
    connection.commit.assert_called_once()

def test_migration_is_noop_when_schema_is_current(self):
    # existing columns = final shape from the spec
    statements = [call.args[0] for call in cursor.execute.call_args_list]
    self.assertFalse(any("ALTER TABLE attendance_reports" in s for s in statements))

def test_migration_failure_does_not_raise(self):
    # cursor.execute raises RuntimeError("offline") on an ALTER statement
    attendance_app.init_db()  # must return without raising
```

- [ ] **Step 2: Run the tests to verify they fail**
  Run: `python -m unittest discover -s tests -v`
  Expected: the three new migration tests fail.

- [ ] **Step 3: Implement schema and migration**
  Rewrite `CREATE_TABLE_SQL` with the final column list from the spec. In `init_db()`, after `existing_columns` is computed, add (keeping the existing `total_online` / `online_male` / `online_female` handling):
  - drop each of `total_locations`, `adults_male`, `adults_female`, `youths_male`, `youths_female`, `ypf_male`, `ypf_female` when present;
  - `CHANGE COLUMN campus_male campus_brothers INT NOT NULL DEFAULT 0` and `CHANGE COLUMN campus_female campus_sisters INT NOT NULL DEFAULT 0` when the old name exists and the new one does not.
  Keep the single `connection.commit()` and the broad exception/log-warning behaviour.

- [ ] **Step 4: Run the tests to verify they pass**
  Run: `python -m unittest discover -s tests -v`
  Expected: all tests pass, including the migration tests.

- [ ] **Step 5: Apply the migration to the live DB and verify**
  Run: `python -c "import app; app.init_db()"`
  Then: `python -c "import app, mysql.connector; c=mysql.connector.connect(**app.DB_CONFIG); cur=c.cursor(); cur.execute('SHOW COLUMNS FROM attendance_reports'); print([r[0] for r in cur.fetchall()]); c.close()"`
  Expected: column names exactly match the spec's table (0 rows, no data loss).

- [ ] **Step 6: Commit**
  `git add app.py tests/test_migration.py && git commit -m "feat: migrate attendance_reports to simplified schema"`

---

### Task 3: Form, styles and client-side logic

**Files:**
- Modify: `templates/index.html`, `static/styles.css`, `static/app.js`, `tests/test_validation.py`

**Interfaces:**
- Consumes: field names from Task 1.

- [ ] **Step 1: Write the failing markup tests**
  In `tests/test_validation.py`: rename `test_rendered_form_shows_twelve_required_fields` to `test_rendered_form_shows_seven_required_fields` and assert `"0 / 7"`; delete `test_campus_exclusion_note_appears_before_location`; replace `test_rendered_form_has_no_campus_fields` with:

```python
def test_rendered_form_has_campus_brothers_and_sisters(self):
    html = attendance_app.app.test_client().get("/").get_data(as_text=True)
    self.assertIn('name="campus_brothers"', html)
    self.assertIn('name="campus_sisters"', html)
    self.assertNotIn("campus_male", html)
    self.assertNotIn("campus_female", html)
    self.assertNotIn("Campus workers and leaders are excluded", html)

def test_rendered_form_has_no_removed_fields(self):
    html = attendance_app.app.test_client().get("/").get_data(as_text=True)
    for name in ("total_locations", "adults_", "youths_", "ypf_"):
        self.assertNotIn(name, html)
    for label in ("Number of church Locations", ">Adults<", ">Youths<", ">YPF<"):
        self.assertNotIn(label, html)
```

- [ ] **Step 2: Run the tests to verify they fail**
  Run: `python -m unittest discover -s tests -v`
  Expected: the four markup tests fail for the expected missing/changed content.

- [ ] **Step 3: Implement the form and JS changes**
  - `templates/index.html`: remove the locations input; remove Adults/Youths/YPF grid rows; keep Children (Boys/Girls); add a Campus row with `name="campus_brothers"` / `name="campus_sisters"` and `data-subtotal="campus"`; delete the `<p class="form-note">` element; change "YPF and Online" copy to "Campus and Online".
  - `static/styles.css`: delete the `.form-note` rule; no new CSS needed (reuse `.grid-row`).
  - `static/app.js`: set `INTEGER_FIELDS` to the Task 1 tuple, `OPTIONAL_FIELDS` to the four optional names, and `CATEGORY_ROWS` to `[{prefix: "children", male: "children_boys", female: "children_girls"}, {prefix: "campus", male: "campus_brothers", female: "campus_sisters"}]`. `updateProgress()` and `updateTotals()` bodies stay as-is.

- [ ] **Step 4: Run the tests to verify they pass**
  Run: `python -m unittest discover -s tests -v`
  Expected: all tests pass; progress markup is `0 / 7`.

- [ ] **Step 5: Commit**
  `git add templates/index.html static/styles.css static/app.js tests/test_validation.py && git commit -m "feat: simplify attendance form fields and totals"`

---

### Task 4: Admin table and CSV export

**Files:**
- Modify: `app.py` (`REPORT_COLUMNS`, `CSV_HEADERS`), `templates/admin.html:77`, `tests/test_admin.py`

**Interfaces:**
- Consumes: field names from Task 1; `fetch_reports()` returns dict rows keyed by `REPORT_COLUMNS`.

- [ ] **Step 1: Write the failing admin tests**
  In `tests/test_admin.py`: update `SAMPLE_ROW` to the final shape (`total_pastors`, `total_workers`, `campus_brothers`, `campus_sisters`, `children_boys`, `children_girls`, `online_male`, `online_female` — remove all other count keys), and:
  - rename `test_export_does_not_include_campus_columns` to `test_export_includes_campus_brothers_and_sisters`, asserting `len(rows[0]) == 13`, `"campus_brothers"` and `"campus_sisters"` present, `"campus_male"`, `"campus_female"` and removed names absent;
  - in `test_export_header_matches_data_columns`, add `self.assertEqual(len(rows[0]), 13)`;
  - in `test_export_neutralises_formula_like_text`, use `hostile = dict(SAMPLE_ROW, campus_brothers="=1+1")` and assert the Campus CSV cell is `"'=1+1"`;
  - rename `test_reports_tab_excludes_campus_from_totals` to `test_reports_tab_includes_campus_in_person_total`, using `row = dict(SAMPLE_ROW, campus_brothers=100, campus_sisters=100)` and asserting `<td class="numeric">213</td>` and `<td class="numeric total">216</td>`.

- [ ] **Step 2: Run the tests to verify they fail**
  Run: `python -m unittest discover -s tests -v`
  Expected: the four updated admin tests fail.

- [ ] **Step 3: Implement admin and CSV columns**
  Set `REPORT_COLUMNS` and `CSV_HEADERS` to the exact lists in the spec. In `templates/admin.html`, set in-person to `row['children_boys'] + row['children_girls'] + row['campus_brothers'] + row['campus_sisters']`. Leave search, deletion, Defaulters and `csv_cell()` unchanged.

- [ ] **Step 4: Run the tests to verify they pass**
  Run: `python -m unittest discover -s tests -v`
  Expected: all tests pass; 13 CSV headers match 13 data cells.

- [ ] **Step 5: Commit**
  `git add app.py templates/admin.html tests/test_admin.py && git commit -m "feat: update admin table and CSV for simplified fields"`

---

### Task 5: Live verification and ledger update

**Files:**
- Modify: `docs/superpowers/plans/2026-11-26-admin-panel-ledger.md`

**Interfaces:**
- Consumes: all tasks above; live DB already migrated in Task 2; dev server on port `8080`.

- [ ] **Step 1: Run the full suite**
  Run: `python -m unittest discover -s tests -v`
  Expected: `Ran N tests`, `OK`, exit code 0.

- [ ] **Step 2: Live submission round-trip**
  Using the app's test client with the real `.env` DB, POST a valid JSON payload: zone `Greater Accra Zone`, region `Kasoa`, division `Weija`, `total_pastors=1`, `total_workers=1`, `children_boys=1`, `children_girls=1`, `campus_brothers=2`, `campus_sisters=3`, `online_male=0`, `online_female=0`. Expect `201 {"ok": true, "id": <n>}`. Verify the row's columns and `reporting_date = 2026-11-29`, then DELETE that row by id. Print only status/column names/row count — never credentials.

- [ ] **Step 3: Browser verification**
  Open `http://127.0.0.1:8080/`. Confirm: no removed labels/inputs; Campus Brothers/Sisters present; `0 / 7` progress; in-person/online/grand totals recalculate; no console errors; no horizontal overflow.

- [ ] **Step 4: Record outcome and commit**
  Append a concise "Field simplification follow-up" section to the ledger with decisions, migration result, test count, live round-trip and browser verification.
  `git add docs/superpowers/plans/2026-11-26-admin-panel-ledger.md && git commit -m "docs: record field simplification verification"`
