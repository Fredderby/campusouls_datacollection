# Institution Name Field Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a required, letters-and-spaces-only "Name of Institution" field after Division, make Children and Campus optional without saying so in the UI, rename the stage heading to "Membership", and carry the value through DB, admin and CSV.

**Architecture:** `ALL_FIELDS` gains `institution_name` via a new `TEXT_FIELDS` tuple, so the generated `INSERT_SQL` picks it up. `validate()` adds a dedicated text check; integer optionality is constant-driven. `init_db()` gains an idempotent `ADD COLUMN`. Form/JS/admin/CSV follow the same field name.

**Tech Stack:** Python 3.12, Flask, mysql-connector-python, vanilla HTML/CSS/JS, unittest.

**Spec:** `docs/superpowers/specs/2026-11-27-institution-name-field-design.md`

## Global Constraints

- `institution_name`: required, trimmed, `^[A-Za-z ]+$`, max 150 characters; digits and all symbols rejected.
- Children and Campus: blank → 0; no UI inscription may say "optional" or "may be left blank".
- Progress: `0 / 6` (zone, region, division, institution_name, total_pastors, total_workers).
- Stage heading: "Membership"; "Church attendance" must not appear in the rendered form.
- DB column `institution_name VARCHAR(150) NOT NULL`; idempotent migration; live table has 0 rows.
- Admin/CSV include the field after `division`; CSV has 14 headers and 14 data cells.
- Test command: `python -m unittest discover -s tests -v`; RED → GREEN per task. No credentials in commits or output.

## Review Focus

- Institution values with digits/symbols must be rejected server-side, not just client-side — Task 1.
- Whitespace-only and over-length institution values must be rejected after trimming — Task 1.
- Repeat migration runs must not issue a second ADD COLUMN — Task 2.
- No rendered text may advertise optionality — Task 3.
- CSV formula escaping still applies to the new column's row values — Task 4.

---

### Task 1: Backend constants and validation

**Files:** `app.py:52-76`, `app.py:173-219`; `tests/test_validation.py`

**Interfaces:**
- Consumes: existing `SELECT_FIELDS`, `INTEGER_FIELDS`, `INSERT_COLUMNS`.
- Produces: `TEXT_FIELDS = SELECT_FIELDS + ("institution_name",)`; `ALL_FIELDS = TEXT_FIELDS + INTEGER_FIELDS`; `OPTIONAL_INTEGER_FIELDS` includes children; `values["institution_name"]` trimmed.

- [ ] **Step 1: Write failing tests** — in `tests/test_validation.py`: add `"institution_name": "Alpha University"` to `required_payload()`; remove children names from `REQUIRED_INTEGERS` and add them to `OPTIONAL_INTEGERS`; add `test_institution_name_accepts_letters_and_spaces` (value `"  Alpha University  "` → `"Alpha University"`, no errors); `test_institution_name_rejects_numbers_and_symbols` (subTest over `"Alpha2"`, `"Alpha-University"`, `"St. John's"`, `"Alpha_University"` → `"institution_name" in errors`); `test_institution_name_rejects_empty_and_too_long` (`""`, `"   "`, `"A"*151`); `test_insert_sql_matches_the_payload_shape` unchanged.
- [ ] **Step 2:** Run `python -m unittest discover -s tests -v`; expect the new tests to FAIL.
- [ ] **Step 3: Implement** — add `TEXT_FIELDS`, extend `ALL_FIELDS`, add children to `OPTIONAL_INTEGER_FIELDS`; in `validate()` add an `institution_name` block: `raw = str(payload.get("institution_name") or "").strip()`; required error "This field is required."; length > 150 error "Use 150 characters or fewer."; `re.fullmatch(r"[A-Za-z ]+", raw)` else "Use letters and spaces only."; otherwise `values["institution_name"] = raw`.
- [ ] **Step 4:** Run the suite; expect all green.
- [ ] **Step 5:** Commit `app.py`, `tests/test_validation.py`.

### Task 2: Schema migration

**Files:** `app.py:78-102`, `app.py:130-162`; `tests/test_migration.py`

- [ ] **Step 1: Write failing test** — `test_migration_adds_institution_name_when_missing`: legacy column set without `institution_name`; assert an execute statement contains `ADD COLUMN institution_name VARCHAR(150)`; and `test_migration_is_noop_when_schema_is_current` extended to include `institution_name` in `CURRENT_COLUMNS`.
- [ ] **Step 2:** Run suite; expect FAIL.
- [ ] **Step 3: Implement** — add `institution_name VARCHAR(150) NOT NULL` after `division` in `CREATE_TABLE_SQL`; in `init_db()` add `if "institution_name" not in existing_columns: cursor.execute("ALTER TABLE attendance_reports ADD COLUMN institution_name VARCHAR(150) NOT NULL DEFAULT ''")`.
- [ ] **Step 4:** Run suite; expect green.
- [ ] **Step 5:** Apply live: `python -c "import app; app.init_db()"`; verify `SHOW COLUMNS FROM attendance_reports` includes `institution_name`. Commit.

### Task 3: Form and client logic

**Files:** `templates/index.html`, `static/app.js`, `tests/test_validation.py`

- [ ] **Step 1: Write failing tests** — update progress assertion to `0 / 6`; add `test_rendered_form_has_institution_name_input` asserting the label, `name="institution_name"`, `pattern="[A-Za-z ]+"`, `maxlength="150"`; `test_rendered_form_uses_membership_heading` asserting "Membership" present and "Church attendance" absent; `test_rendered_form_has_no_optional_inscription` asserting "optional" and "may be left blank" absent.
- [ ] **Step 2:** Run suite; expect FAIL.
- [ ] **Step 3: Implement** — add the input after Division in the Location section; change heading to "Membership"; rewrite rail note to "Use 0 where the count is zero." and stage paragraph to "Membership counts for {{ reporting_date }}. Use 0 where applicable."; initial progress `0 / 6`; in `static/app.js` add `institution_name` to required text fields, move children to `OPTIONAL_FIELDS`.
- [ ] **Step 4:** Run suite; expect green.
- [ ] **Step 5:** Commit.

### Task 4: Admin and CSV

**Files:** `app.py` (`REPORT_COLUMNS`, `CSV_HEADERS`, `fetch_reports`), `templates/admin.html`, `tests/test_admin.py`

- [ ] **Step 1: Write failing tests** — `SAMPLE_ROW` gains `institution_name: "Alpha University"`; CSV header count 14 with `institution_name` after `division` and value present; admin page shows institution and `?q=Alpha` finds it.
- [ ] **Step 2:** Run suite; expect FAIL.
- [ ] **Step 3: Implement** — insert `institution_name` after `division` in both tuples, add an Institution column to `templates/admin.html`, extend the `?q=` WHERE clause with `institution_name LIKE %s ESCAPE '!'` and its parameter.
- [ ] **Step 4:** Run suite; expect green.
- [ ] **Step 5:** Commit.

### Task 5: Live verification, docs and push

- [ ] **Step 1:** Full suite green.
- [ ] **Step 2:** Live POST with `institution_name="  Alpha University  "` → 201; verify stored value trimmed; delete the row.
- [ ] **Step 3:** Browser at 8080: field visible after Division, rejects "Alpha2", progress `0 / 6`, "Membership" heading, no "optional" text, no console errors/overflow.
- [ ] **Step 4:** Append outcome to `docs/superpowers/plans/2026-11-26-admin-panel-ledger.md`; commit; push `main` to origin (no extra branch, per user instruction).
