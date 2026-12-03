"""Sunday attendance data collection form.

A deliberately small Flask app: one page, one hierarchy endpoint, one submit endpoint.
All configuration comes from .env; the zone/region/division tree comes from zones.py.
"""

import csv
import hmac
import io
import os
import re
import secrets
from datetime import date

import mysql.connector
from dotenv import load_dotenv
from flask import (
    Flask,
    Response,
    jsonify,
    redirect,
    render_template,
    request,
    send_file,
    session,
    url_for,
)

from zones import ZONE_STRUCTURE, get_divisions_by_region, get_regions_by_zone

load_dotenv()

REPORTING_DATE = date(2026, 11, 29)
REPORTING_LABEL = "Sunday, 29 November 2026"

app = Flask(__name__)
# A stable key is only needed for signed cookies; real admin access is gated
# by ADMIN_USER / ADMIN_PASSWORD / SECRET_KEY below.
app.config["SECRET_KEY"] = os.getenv("SECRET_KEY") or secrets.token_hex(32)
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"

DB_KEYS = ("DB_HOST", "DB_PORT", "DB_USER", "DB_PASSWORD", "DB_NAME")
DB_CONFIG = {
    "host": os.getenv("DB_HOST"),
    "port": int(os.getenv("DB_PORT") or 3306),
    "user": os.getenv("DB_USER"),
    "password": os.getenv("DB_PASSWORD"),
    "database": os.getenv("DB_NAME"),
}

INTEGER_FIELDS = (
    "total_pastors",
    "workers_brothers",
    "workers_sisters",
    "campus_brothers",
    "campus_sisters",
    "children_boys",
    "children_girls",
    "online_male",
    "online_female",
)

SELECT_FIELDS = ("zone", "region", "division")
TEXT_FIELDS = SELECT_FIELDS + ("institution_name",)
OPTIONAL_INTEGER_FIELDS = (
    "campus_brothers",
    "campus_sisters",
    "children_boys",
    "children_girls",
    "online_male",
    "online_female",
)
ALL_FIELDS = TEXT_FIELDS + INTEGER_FIELDS
LEGACY_IGNORED_FIELDS = {"campus_male", "campus_female"}

CREATE_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS attendance_reports (
    id              INT AUTO_INCREMENT PRIMARY KEY,
    zone            VARCHAR(120) NOT NULL,
    region          VARCHAR(120) NOT NULL,
    division        VARCHAR(120) NOT NULL,
    institution_name VARCHAR(150) NOT NULL,
    total_pastors   INT NOT NULL,
    workers_brothers INT NOT NULL DEFAULT 0,
    workers_sisters  INT NOT NULL DEFAULT 0,
    campus_brothers INT NOT NULL DEFAULT 0,
    campus_sisters  INT NOT NULL DEFAULT 0,
    children_boys   INT NOT NULL,
    children_girls  INT NOT NULL,
    online_male     INT NOT NULL DEFAULT 0,
    online_female   INT NOT NULL DEFAULT 0,
    reporting_date  DATE NOT NULL,
    submitted_at    DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
)
"""

DELETE_REPORT_SQL = "DELETE FROM attendance_reports WHERE id = %s"

INSERT_COLUMNS = ALL_FIELDS + ("reporting_date",)
INSERT_SQL = """
INSERT INTO attendance_reports ({columns})
VALUES ({placeholders})
""".format(
    columns=", ".join(INSERT_COLUMNS),
    placeholders=", ".join(["%s"] * len(INSERT_COLUMNS)),
)


def get_connection():
    """Open a MySQL connection, raising a clear error if .env is incomplete."""
    missing = [key for key in DB_KEYS if not os.getenv(key)]
    if missing:
        raise RuntimeError(
            "Missing database configuration: " + ", ".join(missing)
        )
    return mysql.connector.connect(**DB_CONFIG)


def init_db():
    """Create the table on startup; keep the app usable if the DB is offline."""
    try:
        connection = get_connection()
        try:
            cursor = connection.cursor()
            cursor.execute(CREATE_TABLE_SQL)
            # Older versions stored a single total_online column; add the new
            # gender-specific columns without disturbing any existing rows.
            cursor.execute(
                """SELECT COLUMN_NAME FROM information_schema.COLUMNS
                   WHERE TABLE_SCHEMA = %s AND TABLE_NAME = %s""",
                (DB_CONFIG["database"], "attendance_reports"),
            )
            existing_columns = {row[0] for row in cursor.fetchall()}
            if "total_online" in existing_columns:
                cursor.execute(
                    "ALTER TABLE attendance_reports "
                    "MODIFY COLUMN total_online INT NOT NULL DEFAULT 0"
                )
            for column in ("online_male", "online_female"):
                if column not in existing_columns:
                    cursor.execute(
                        f"ALTER TABLE attendance_reports "
                        f"ADD COLUMN {column} INT NOT NULL DEFAULT 0"
                    )
            if "institution_name" not in existing_columns:
                cursor.execute(
                    "ALTER TABLE attendance_reports "
                    "ADD COLUMN institution_name VARCHAR(150) NOT NULL DEFAULT ''"
                )
            for column in ("workers_brothers", "workers_sisters"):
                if column not in existing_columns:
                    cursor.execute(
                        f"ALTER TABLE attendance_reports "
                        f"ADD COLUMN {column} INT NOT NULL DEFAULT 0"
                    )
            if "total_workers" in existing_columns:
                cursor.execute(
                    "ALTER TABLE attendance_reports DROP COLUMN total_workers"
                )
            for column in (
                "total_locations", "adults_male", "adults_female",
                "youths_male", "youths_female", "ypf_male", "ypf_female",
            ):
                if column in existing_columns:
                    cursor.execute(
                        f"ALTER TABLE attendance_reports DROP COLUMN {column}"
                    )
            for old, new in (
                ("campus_male", "campus_brothers"),
                ("campus_female", "campus_sisters"),
            ):
                if old in existing_columns and new not in existing_columns:
                    cursor.execute(
                        f"ALTER TABLE attendance_reports CHANGE COLUMN {old} {new} "
                        "INT NOT NULL DEFAULT 0"
                    )
            connection.commit()
            cursor.close()
        finally:
            connection.close()
    except Exception as exc:  # noqa: BLE001 - startup must never hard-fail
        app.logger.warning("Database not available at startup: %s", exc)


def read_payload():
    """Accept JSON (browser) or form-encoded data (curl / plain HTML clients)."""
    if request.is_json:
        data = request.get_json(silent=True)
        return data if isinstance(data, dict) else {}
    return request.form.to_dict()


def validate(payload):
    """Return (clean_values, errors). Optional counts default to zero."""
    errors = {}
    values = {}

    for key in payload:
        if key not in ALL_FIELDS and key not in LEGACY_IGNORED_FIELDS:
            errors[key] = "Unexpected field."

    zone = str(payload.get("zone") or "").strip()
    region = str(payload.get("region") or "").strip()
    division = str(payload.get("division") or "").strip()

    if not zone:
        errors["zone"] = "Please select your zone."
    elif zone not in ZONE_STRUCTURE:
        errors["zone"] = "Select a valid zone."

    if not region:
        errors["region"] = "Please select your region."
    elif zone in ZONE_STRUCTURE and zone not in errors:
        if region not in get_regions_by_zone(zone):
            errors["region"] = "Select a valid region for this zone."

    if not division:
        errors["division"] = "Please select your division."
    elif zone in ZONE_STRUCTURE and region and "region" not in errors:
        if division not in get_divisions_by_region(zone, region):
            errors["division"] = "Select a valid division for this region."

    for key in SELECT_FIELDS:
        if key not in errors:
            values[key] = {"zone": zone, "region": region, "division": division}[key]

    institution_raw = str(payload.get("institution_name") or "").strip()
    if not institution_raw:
        errors["institution_name"] = "This field is required."
    elif len(institution_raw) > 150:
        errors["institution_name"] = "Use 150 characters or fewer."
    elif not re.fullmatch(r"[A-Za-z ]+", institution_raw):
        errors["institution_name"] = "Use letters and spaces only."
    else:
        values["institution_name"] = institution_raw

    for key in INTEGER_FIELDS:
        raw = str(payload.get(key) or "").strip()
        if raw == "":
            if key in OPTIONAL_INTEGER_FIELDS:
                values[key] = 0
            else:
                errors[key] = "This field is required."
        elif not re.fullmatch(r"[0-9]+", raw):
            errors[key] = "Enter a whole number of 0 or more."
        else:
            values[key] = int(raw)

    return values, errors


@app.route("/")
def index():
    return render_template(
        "index.html",
        reporting_date=REPORTING_LABEL,
        reporting_iso=REPORTING_DATE.isoformat(),
    )


@app.route("/logo")
def logo():
    """Serve the crest from the project root, tolerant of .jpg / .JPG casing."""
    for filename in ("logo.jpg", "logo.JPG"):
        path = os.path.join(app.root_path, filename)
        if os.path.isfile(path):
            return send_file(path, mimetype="image/jpeg")
    return "", 404


@app.route("/api/hierarchy")
def hierarchy():
    return jsonify(ZONE_STRUCTURE)


@app.route("/submit", methods=["POST"])
def submit():
    values, errors = validate(read_payload())
    if errors:
        return jsonify({"ok": False, "errors": errors}), 400

    params = [values[key] for key in ALL_FIELDS] + [REPORTING_DATE.isoformat()]

    connection = None
    try:
        connection = get_connection()
        cursor = connection.cursor()
        cursor.execute(INSERT_SQL, tuple(params))
        new_id = cursor.lastrowid
        connection.commit()
        cursor.close()
        return jsonify({"ok": True, "id": new_id}), 201
    except Exception as exc:  # noqa: BLE001 - never leak DB details to the client
        app.logger.exception("Failed to save submission: %s", exc)
        if connection is not None:
            try:
                connection.rollback()
            except Exception:  # noqa: BLE001
                pass
        return (
            jsonify(
                {
                    "ok": False,
                    "message": "We could not save your report right now. Please try again.",
                }
            ),
            500,
        )
    finally:
        if connection is not None:
            try:
                connection.close()
            except Exception:  # noqa: BLE001
                pass


# ---------- Admin area ----------

REPORT_COLUMNS = (
    "id", "zone", "region", "division", "institution_name",
    "reporting_date", "submitted_at",
    "total_pastors", "workers_brothers", "workers_sisters",
    "campus_brothers", "campus_sisters",
    "children_boys", "children_girls", "online_male", "online_female",
)

CSV_HEADERS = (
    "zone", "region", "division", "institution_name",
    "reporting_date", "submitted_at",
    "pastors", "workers_brothers", "workers_sisters",
    "campus_brothers", "campus_sisters",
    "children_boys", "children_girls", "online_male", "online_female",
)


def csv_cell(value):
    """Keep spreadsheet apps from evaluating a text cell as a formula."""
    text = "" if value is None else str(value)
    if text.startswith(("=", "+", "-", "@")):
        return "'" + text
    return text


def format_institution_name(value):
    """Present institution names in title case, whatever casing was submitted."""
    return " ".join(str(value or "").split()).title()


REPORT_SORT_OPTIONS = ("division", "newest")


def normalize_report_sort(value):
    """Keep the report order to the two supported, predictable choices."""
    return value if value in REPORT_SORT_OPTIONS else "division"


@app.template_filter("stamp_parts")
def stamp_parts(value):
    """Split a submission timestamp into printable date and time parts."""
    if value is None:
        return {"date": "", "time": ""}
    if hasattr(value, "strftime"):
        return {"date": value.strftime("%Y-%m-%d"), "time": value.strftime("%H:%M")}
    text = str(value).strip().replace("T", " ")
    date_part, _, time_part = text.partition(" ")
    return {"date": date_part, "time": time_part[:5]}


PLACEHOLDER_ADMIN_PASSWORDS = {"replace-with-a-strong-password", "changeme", "password"}


def admin_available():
    """Admin stays locked until all three secrets are present and not placeholders."""
    if not all(os.getenv(key) for key in ("ADMIN_USER", "ADMIN_PASSWORD", "SECRET_KEY")):
        return False
    return os.getenv("ADMIN_PASSWORD") not in PLACEHOLDER_ADMIN_PASSWORDS


def secure_compare(left, right):
    """Constant-time comparison that also accepts non-ASCII form input."""
    return hmac.compare_digest(left.encode("utf-8"), right.encode("utf-8"))


def admin_csrf_token():
    """Return the signed-in admin's form token, creating it on first use."""
    token = session.get("csrf_token")
    if not token:
        token = secrets.token_urlsafe(32)
        session["csrf_token"] = token
    return token


def is_admin():
    return admin_available() and session.get("admin") is True


def require_admin():
    """Return a redirect response when signed out, otherwise None."""
    if not is_admin():
        return redirect(url_for("admin_login"))
    return None


NEW_SUBMISSION_COLUMNS = (
    "id", "zone", "region", "division", "institution_name", "submitted_at",
)


def fetch_new_submissions(since=0, limit=50):
    """Return submissions newer than an id cursor, oldest first."""
    columns = ", ".join(NEW_SUBMISSION_COLUMNS)
    sql = (
        f"SELECT {columns} FROM attendance_reports "
        "WHERE id > %s ORDER BY id ASC LIMIT %s"
    )
    connection = None
    try:
        connection = get_connection()
        cursor = connection.cursor(dictionary=True)
        cursor.execute(sql, (int(since), int(limit)))
        items = cursor.fetchall()
        cursor.close()
        return [
            dict(item, institution_name=format_institution_name(item.get("institution_name")))
            for item in items
        ]
    finally:
        if connection is not None:
            try:
                connection.close()
            except Exception:  # noqa: BLE001
                pass


def fetch_latest_id():
    """Return the highest submission id, or zero when it cannot be read."""
    connection = None
    try:
        connection = get_connection()
        cursor = connection.cursor()
        cursor.execute("SELECT COALESCE(MAX(id), 0) FROM attendance_reports")
        latest = cursor.fetchone()[0]
        cursor.close()
        return int(latest or 0)
    except Exception as exc:  # noqa: BLE001 - polling must stay silent on failure
        app.logger.warning("Could not read latest submission id: %s", exc)
        return 0
    finally:
        if connection is not None:
            try:
                connection.close()
            except Exception:  # noqa: BLE001
                pass


@app.route("/admin/api/submissions")
def admin_submission_updates():
    """Authenticated cursor endpoint used by the admin live alert."""
    if not is_admin():
        return jsonify({"ok": False, "message": "Authentication required."}), 401

    raw_since = request.args.get("since", "0")
    try:
        since = int(raw_since)
        if since < 0:
            raise ValueError
    except (TypeError, ValueError):
        return jsonify({"ok": False, "message": "Invalid cursor."}), 400

    try:
        items = fetch_new_submissions(since)
        latest_id = fetch_latest_id()
    except Exception as exc:  # noqa: BLE001 - never leak DB details to the client
        app.logger.warning("Submission updates unavailable: %s", exc)
        return jsonify({"ok": False, "message": "Updates unavailable."}), 503

    return jsonify({"ok": True, "items": items, "latest_id": latest_id})


def fetch_reports(query="", sort="division"):
    """Return reports grouped by division, or newest first."""
    query = (query or "").strip()
    sort = normalize_report_sort(sort)
    columns = ", ".join(REPORT_COLUMNS)
    sql = f"SELECT {columns} FROM attendance_reports"
    params = ()
    if query:
        escaped = query.replace("!", "!!").replace("%", "!%").replace("_", "!_")
        like = f"%{escaped}%"
        sql += (
            " WHERE zone LIKE %s ESCAPE '!' OR region LIKE %s ESCAPE '!' "
            "OR division LIKE %s ESCAPE '!' OR institution_name LIKE %s ESCAPE '!'"
        )
        params = (like, like, like, like)
    if sort == "newest":
        sql += " ORDER BY submitted_at DESC, id DESC"
    else:
        sql += (
            " ORDER BY division ASC, institution_name ASC, "
            "submitted_at DESC, id DESC"
        )

    connection = None
    try:
        connection = get_connection()
        cursor = connection.cursor(dictionary=True)
        cursor.execute(sql, params)
        rows = cursor.fetchall()
        cursor.close()
        return [
            dict(row, institution_name=format_institution_name(row.get("institution_name")))
            for row in rows
        ]
    except Exception as exc:  # noqa: BLE001 - the route shows a clear error state
        app.logger.warning("Could not load reports: %s", exc)
        raise
    finally:
        if connection is not None:
            try:
                connection.close()
            except Exception:  # noqa: BLE001
                pass


def fetch_report_by_id(report_id):
    """Return one report by id, or None when it does not exist."""
    columns = ", ".join(REPORT_COLUMNS)
    connection = None
    try:
        connection = get_connection()
        cursor = connection.cursor(dictionary=True)
        cursor.execute(
            f"SELECT {columns} FROM attendance_reports WHERE id = %s",
            (report_id,),
        )
        row = cursor.fetchone()
        cursor.close()
        if row is None:
            return None
        return dict(
            row, institution_name=format_institution_name(row.get("institution_name"))
        )
    except Exception as exc:  # noqa: BLE001 - the route shows a clear error state
        app.logger.warning("Could not load report %s: %s", report_id, exc)
        raise
    finally:
        if connection is not None:
            try:
                connection.close()
            except Exception:  # noqa: BLE001
                pass


def fetch_reports_for_date(reporting_date):
    """Return every report submitted for one Sunday, newest first."""
    columns = ", ".join(REPORT_COLUMNS)
    connection = None
    try:
        connection = get_connection()
        cursor = connection.cursor(dictionary=True)
        cursor.execute(
            f"""SELECT {columns} FROM attendance_reports
                WHERE reporting_date = %s
                ORDER BY submitted_at DESC, id DESC""",
            (reporting_date,),
        )
        rows = cursor.fetchall()
        cursor.close()
        return [
            dict(row, institution_name=format_institution_name(row.get("institution_name")))
            for row in rows
        ]
    except Exception as exc:  # noqa: BLE001 - the route shows a clear error state
        app.logger.warning("Could not load reports for %s: %s", reporting_date, exc)
        raise
    finally:
        if connection is not None:
            try:
                connection.close()
            except Exception:  # noqa: BLE001
                pass


REPORT_COMPARE_FIELDS = (
    "total_pastors",
    "workers_brothers",
    "workers_sisters",
    "campus_brothers",
    "campus_sisters",
    "children_boys",
    "children_girls",
    "online_male",
    "online_female",
)


def _clean_institution_name(value):
    """Collapse repeated spaces without changing the submitted capitalisation."""
    return " ".join(str(value or "").split())


def find_duplicate_institutions(rows):
    """Return institution-level duplicate groups for the reporting Sunday.

    A duplicate is the same institution submitting more than once in the same
    zone, region and division on the same Sunday. Names are matched ignoring
    case and repeated spaces. The newest submission is marked as the one that
    counts; older submissions are flagged as duplicates or revisions.
    """
    by_institution = {}
    for row in rows:
        zone = row.get("zone")
        region = row.get("region")
        division = row.get("division")
        institution = _clean_institution_name(row.get("institution_name"))
        reporting_date = str(row.get("reporting_date") or "")
        if not (zone and region and division and institution and reporting_date):
            continue
        key = (zone, region, division, reporting_date, institution.casefold())
        by_institution.setdefault(key, []).append(row)

    duplicates = []
    for (zone, region, division, _, _), subs in by_institution.items():
        if len(subs) < 2:
            continue
        subs_sorted = sorted(
            subs,
            key=lambda r: (str(r.get("submitted_at") or ""), r.get("id") or 0),
            reverse=True,
        )
        submissions = [
            dict(row, is_latest=(index == 0))
            for index, row in enumerate(subs_sorted)
        ]
        figures = {
            tuple(_count(row.get(field)) for field in REPORT_COMPARE_FIELDS)
            for row in subs_sorted
        }
        duplicates.append(
            {
                "zone": zone,
                "region": region,
                "division": division,
                "institution_name": _clean_institution_name(
                    subs_sorted[0].get("institution_name")
                ),
                "count": len(subs_sorted),
                "duplicates_count": len(subs_sorted) - 1,
                "figures_match": len(figures) == 1,
                "submissions": submissions,
            }
        )

    duplicates.sort(
        key=lambda d: (
            -d["count"],
            d["zone"],
            d["region"],
            d["division"],
            d["institution_name"].casefold(),
        )
    )
    return duplicates


def _count(value):
    """Treat blanks and stray values as zero so the printed totals stay numeric."""
    try:
        return max(0, int(value or 0))
    except (TypeError, ValueError):
        return 0


def _report_metrics(row):
    """Use the same attendance definitions as the Reports tab."""
    in_person_male = _count(row.get("campus_brothers")) + _count(row.get("children_boys"))
    in_person_female = _count(row.get("campus_sisters")) + _count(row.get("children_girls"))
    online_male = _count(row.get("online_male"))
    online_female = _count(row.get("online_female"))
    in_person = in_person_male + in_person_female
    online = online_male + online_female
    return {
        "in_person": in_person,
        "in_person_male": in_person_male,
        "in_person_female": in_person_female,
        "online": online,
        "online_male": online_male,
        "online_female": online_female,
        "total": in_person + online,
    }


def _share(value, whole):
    return round(value * 100 / whole, 1) if whole else 0.0


def build_breakdown(rows):
    """Roll submitted rows into hierarchy-ordered zone, region and division totals.

    Only the newest submission per division counts, and only divisions present in
    ``ZONE_STRUCTURE`` are shown. Empty regions and zones are omitted.
    """
    latest = {}
    for row in rows:
        zone = row.get("zone")
        region = row.get("region")
        division = row.get("division")
        if not (zone and region and division):
            continue
        order = (str(row.get("submitted_at") or ""), _count(row.get("id")))
        key = (zone, region, division)
        if key not in latest or order > latest[key][0]:
            latest[key] = (order, row)

    zones = []
    workforce = {"pastors": 0, "workers_brothers": 0, "workers_sisters": 0}
    for zone_name, zone_regions in ZONE_STRUCTURE.items():
        regions = []
        for region_name, region_divisions in zone_regions.items():
            divisions = []
            for division_name in region_divisions:
                entry = latest.get((zone_name, region_name, division_name))
                if entry is None:
                    continue
                row = entry[1]
                workforce["pastors"] += _count(row.get("total_pastors"))
                workforce["workers_brothers"] += _count(row.get("workers_brothers"))
                workforce["workers_sisters"] += _count(row.get("workers_sisters"))
                divisions.append(
                    {
                        "name": division_name,
                        "institution": format_institution_name(row.get("institution_name")),
                        **_report_metrics(row),
                        "submitted_at": row.get("submitted_at") or "",
                    }
                )
            if not divisions:
                continue
            regions.append(
                {
                    "name": region_name,
                    "divisions": divisions,
                    "divisions_count": len(divisions),
                    **{
                        key: sum(division[key] for division in divisions)
                        for key in (
                            "in_person",
                            "in_person_male",
                            "in_person_female",
                            "online",
                            "online_male",
                            "online_female",
                            "total",
                        )
                    },
                }
            )
        if not regions:
            continue
        zones.append(
            {
                "name": zone_name,
                "regions": regions,
                "divisions_count": sum(region["divisions_count"] for region in regions),
                **{
                    key: sum(region[key] for region in regions)
                    for key in (
                        "in_person",
                        "in_person_male",
                        "in_person_female",
                        "online",
                        "online_male",
                        "online_female",
                        "total",
                    )
                },
            }
        )

    totals = {
        "in_person": sum(zone["in_person"] for zone in zones),
        "in_person_male": sum(zone["in_person_male"] for zone in zones),
        "in_person_female": sum(zone["in_person_female"] for zone in zones),
        "online": sum(zone["online"] for zone in zones),
        "online_male": sum(zone["online_male"] for zone in zones),
        "online_female": sum(zone["online_female"] for zone in zones),
        "total": sum(zone["total"] for zone in zones),
        "divisions_count": sum(zone["divisions_count"] for zone in zones),
        "regions_count": sum(len(zone["regions"]) for zone in zones),
        "zones_count": len(zones),
    }
    for zone in zones:
        zone["share"] = _share(zone["total"], totals["total"])
        for region in zone["regions"]:
            region["share"] = _share(region["total"], zone["total"])
    return {"zones": zones, "totals": totals, "workforce": workforce}


def build_zonal_breakdown(rows):
    """Flatten the hierarchy into three tables with no institution names."""
    breakdown = build_breakdown(rows)
    zones = []
    regions = []
    divisions = []

    for zone in breakdown["zones"]:
        zones.append(
            {
                "name": zone["name"],
                "divisions_count": zone["divisions_count"],
                **{
                    key: zone[key]
                    for key in ("in_person", "online", "total", "share")
                },
            }
        )
        for region in zone["regions"]:
            regions.append(
                {
                    "name": region["name"],
                    "zone": zone["name"],
                    "divisions_count": region["divisions_count"],
                    **{
                        key: region[key]
                        for key in ("in_person", "online", "total", "share")
                    },
                }
            )
            for division in region["divisions"]:
                divisions.append(
                    {
                        "name": division["name"],
                        "region": region["name"],
                        "zone": zone["name"],
                        "institution_count": 1,
                        **{
                            key: division[key]
                            for key in ("in_person", "online", "total")
                        },
                    }
                )

    return {
        "zones": zones,
        "regions": regions,
        "divisions": divisions,
        "totals": breakdown["totals"],
    }


def build_institution_breakdown(rows):
    """List institutions with totals only, ranked by attendance."""
    breakdown = build_breakdown(rows)
    institutions = [
        {
            "name": format_institution_name(division["institution"]) or "Institution not recorded",
            **{
                key: division[key]
                for key in ("in_person", "online", "total")
            },
        }
        for zone in breakdown["zones"]
        for region in zone["regions"]
        for division in region["divisions"]
    ]
    institutions.sort(key=lambda row: (-row["total"], row["name"].casefold()))
    return {"institutions": institutions, "totals": breakdown["totals"]}


TOTALS_FIELDS = (
    "total_pastors",
    "workers_brothers",
    "workers_sisters",
    "campus_brothers",
    "campus_sisters",
    "children_boys",
    "children_girls",
    "online_male",
    "online_female",
)


def build_totals(rows):
    """Sum every collected field across the newest submission per division."""
    latest = {}
    for row in rows:
        zone = row.get("zone")
        region = row.get("region")
        division = row.get("division")
        if not (zone and region and division):
            continue
        order = (str(row.get("submitted_at") or ""), _count(row.get("id")))
        key = (zone, region, division)
        if key not in latest or order > latest[key][0]:
            latest[key] = (order, row)

    fields = {
        field: sum(_count(entry[1].get(field)) for entry in latest.values())
        for field in TOTALS_FIELDS
    }
    in_person = sum(
        fields[field]
        for field in ("campus_brothers", "campus_sisters", "children_boys", "children_girls")
    )
    online = fields["online_male"] + fields["online_female"]

    groups = [
        {
            "key": "workforce",
            "index": "01",
            "title": "Church workforce",
            "metrics": [
                {
                    "label": "Number of Pastors",
                    "value": fields["total_pastors"],
                    "featured": True,
                },
                {
                    "label": "Church Workers — Brothers",
                    "value": fields["workers_brothers"],
                },
                {
                    "label": "Church Workers — Sisters",
                    "value": fields["workers_sisters"],
                },
            ],
        },
        {
            "key": "campus",
            "index": "02",
            "title": "Campus",
            "metrics": [
                {
                    "label": "Campus Brothers",
                    "value": fields["campus_brothers"],
                },
                {
                    "label": "Campus Sisters",
                    "value": fields["campus_sisters"],
                },
            ],
        },
        {
            "key": "children",
            "index": "03",
            "title": "Children",
            "metrics": [
                {
                    "label": "Children — Boys",
                    "value": fields["children_boys"],
                },
                {
                    "label": "Children — Girls",
                    "value": fields["children_girls"],
                },
            ],
        },
        {
            "key": "online",
            "index": "04",
            "title": "Online attendees",
            "metrics": [
                {
                    "label": "Online Attendees — Male",
                    "value": fields["online_male"],
                },
                {
                    "label": "Online Attendees — Female",
                    "value": fields["online_female"],
                },
            ],
        },
    ]

    return {
        "fields": fields,
        "groups": groups,
        "summary": {
            "in_person": in_person,
            "online": online,
            "total": in_person + online,
            "divisions_count": len(latest),
        },
    }


def fetch_submitted_pairs(reporting_date):
    """Return (zone, region, division) tuples submitted for one report date."""
    connection = None
    try:
        connection = get_connection()
        cursor = connection.cursor(dictionary=True)
        cursor.execute(
            """SELECT DISTINCT zone, region, division FROM attendance_reports
               WHERE reporting_date = %s""",
            (reporting_date,),
        )
        pairs = [
            (row["zone"], row["region"], row["division"])
            for row in cursor.fetchall()
        ]
        cursor.close()
        return pairs
    except Exception as exc:  # noqa: BLE001 - the route shows a clear error state
        app.logger.warning("Could not load submitted divisions: %s", exc)
        raise
    finally:
        if connection is not None:
            try:
                connection.close()
            except Exception:  # noqa: BLE001
                pass


def find_defaulters(reporting_date, submitted_pairs):
    """List every division in zones.py absent from submitted_pairs for this date.

    ``reporting_date`` is the date the caller filtered ``submitted_pairs`` by;
    the comparison itself is on the full (zone, region, division) path.
    """
    submitted = {tuple(pair) for pair in submitted_pairs}
    missing = []
    for zone, regions in ZONE_STRUCTURE.items():
        for region, divisions in regions.items():
            for division in divisions:
                if (zone, region, division) not in submitted:
                    missing.append(
                        {"zone": zone, "region": region, "division": division}
                    )
    return missing


@app.route("/admin/login", methods=["GET", "POST"])
def admin_login():
    if request.method == "POST":
        if not admin_available():
            return (
                render_template(
                    "admin_login.html",
                    error="Admin is not configured. Set ADMIN_USER, ADMIN_PASSWORD and SECRET_KEY in .env.",
                ),
                503,
            )
        username = request.form.get("username", "")
        password = request.form.get("password", "")
        user_ok = secure_compare(username, os.getenv("ADMIN_USER") or "")
        pass_ok = secure_compare(password, os.getenv("ADMIN_PASSWORD") or "")
        if user_ok and pass_ok:
            session.clear()
            session["admin"] = True
            return redirect(url_for("admin"))
        return (
            render_template(
                "admin_login.html", error="Those credentials were not recognised."
            ),
            401,
        )
    if not admin_available():
        return (
            render_template(
                "admin_login.html",
                error="Admin is not configured. Set ADMIN_USER, ADMIN_PASSWORD and SECRET_KEY in .env.",
            ),
            503,
        )
    return render_template("admin_login.html", error=None)


@app.route("/admin/logout", methods=["POST"])
def admin_logout():
    session.clear()
    return redirect(url_for("admin_login"))


@app.route("/admin")
def admin():
    gate = require_admin()
    if gate is not None:
        return gate

    tab = request.args.get("tab", "reports")
    if tab not in ("reports", "defaulters", "breakdown", "zonal", "institutions", "totals", "duplicates"):
        tab = "reports"
    query = request.args.get("q", "").strip()
    sort = normalize_report_sort(request.args.get("sort", "division"))

    rows = []
    missing = []
    breakdown = None
    zonal = None
    institutions = None
    totals = None
    duplicates = None
    data_error = None
    try:
        if tab == "reports":
            rows = fetch_reports(query, sort)
        elif tab == "defaulters":
            pairs = fetch_submitted_pairs(REPORTING_DATE.isoformat())
            missing = find_defaulters(REPORTING_DATE.isoformat(), pairs)
        elif tab == "breakdown":
            breakdown = build_breakdown(
                fetch_reports_for_date(REPORTING_DATE.isoformat())
            )
        elif tab == "zonal":
            zonal = build_zonal_breakdown(
                fetch_reports_for_date(REPORTING_DATE.isoformat())
            )
        elif tab == "institutions":
            institutions = build_institution_breakdown(
                fetch_reports_for_date(REPORTING_DATE.isoformat())
            )
        elif tab == "totals":
            totals = build_totals(
                fetch_reports_for_date(REPORTING_DATE.isoformat())
            )
        else:
            duplicates = find_duplicate_institutions(
                fetch_reports_for_date(REPORTING_DATE.isoformat())
            )
    except Exception as exc:  # noqa: BLE001 - never present stale data as current
        app.logger.warning("Admin data unavailable: %s", exc)
        rows = []
        missing = []
        breakdown = None
        zonal = None
        institutions = None
        totals = None
        duplicates = None
        data_error = "Could not load reports. Check the database connection and try again."

    template = {
        "breakdown": "admin_breakdown.html",
        "zonal": "admin_zonal.html",
        "institutions": "admin_institutions.html",
        "totals": "admin_totals.html",
        "duplicates": "admin_duplicates.html",
    }.get(tab, "admin.html")
    return render_template(
        template,
        tab=tab,
        query=query,
        sort=sort,
        rows=rows,
        missing=missing,
        breakdown=breakdown,
        zonal=zonal,
        institutions=institutions,
        totals=totals,
        duplicates=duplicates,
        latest_id=fetch_latest_id(),
        data_error=data_error,
        reporting_date=REPORTING_LABEL,
        csrf_token=admin_csrf_token(),
        deleted=request.args.get("deleted") == "1",
    )


@app.route("/admin/reports/<int:report_id>")
def admin_report_detail(report_id):
    gate = require_admin()
    if gate is not None:
        return gate

    query = request.args.get("q", "").strip()
    sort = normalize_report_sort(request.args.get("sort", "division"))
    try:
        report = fetch_report_by_id(report_id)
    except Exception as exc:  # noqa: BLE001 - surface a clean error page
        app.logger.warning("Could not load report %s: %s", report_id, exc)
        return Response(
            "Could not load this report. Check the database connection and try again.",
            status=503,
            mimetype="text/plain",
        )
    if report is None:
        return Response("Report not found.", status=404, mimetype="text/plain")

    in_person = sum(
        _count(report.get(field))
        for field in (
            "campus_brothers",
            "campus_sisters",
            "children_boys",
            "children_girls",
        )
    )
    online = _count(report.get("online_male")) + _count(report.get("online_female"))

    return render_template(
        "admin_report_detail.html",
        tab="reports",
        report=report,
        query=query,
        sort=sort,
        in_person=in_person,
        online=online,
        grand_total=in_person + online,
        reporting_date=REPORTING_LABEL,
        csrf_token=admin_csrf_token(),
    )


@app.route("/admin/reports/<int:report_id>/delete", methods=["POST"])
def admin_delete_report(report_id):
    gate = require_admin()
    if gate is not None:
        return gate

    submitted_token = request.form.get("csrf_token", "")
    expected_token = session.get("csrf_token", "")
    if not expected_token or not secure_compare(submitted_token, expected_token):
        return Response("Invalid form token.", status=400, mimetype="text/plain")

    query = request.form.get("q", "").strip()
    sort = normalize_report_sort(request.form.get("sort", "division"))
    origin_tab = request.form.get("tab", "reports")
    if origin_tab not in ("reports", "duplicates"):
        origin_tab = "reports"
    connection = None
    try:
        connection = get_connection()
        cursor = connection.cursor()
        cursor.execute(DELETE_REPORT_SQL, (report_id,))
        connection.commit()
        cursor.close()
    except Exception as exc:  # noqa: BLE001 - surface DB errors, never guess success
        app.logger.warning("Could not delete report: %s", exc)
        return Response(
            "Could not delete report. Check the database connection and try again.",
            status=503,
            mimetype="text/plain",
        )
    finally:
        if connection is not None:
            try:
                connection.close()
            except Exception:  # noqa: BLE001
                pass

    if origin_tab == "duplicates":
        return redirect(url_for("admin", tab="duplicates", deleted=1))
    return redirect(url_for("admin", tab="reports", q=query, sort=sort, deleted=1))


@app.route("/admin/export.csv")
def admin_export():
    gate = require_admin()
    if gate is not None:
        return gate

    query = request.args.get("q", "").strip()
    sort = normalize_report_sort(request.args.get("sort", "division"))
    try:
        rows = fetch_reports(query, sort)
    except Exception as exc:  # noqa: BLE001
        app.logger.warning("Admin export unavailable: %s", exc)
        return Response(
            "Could not load reports. Check the database connection and try again.",
            status=503,
            mimetype="text/plain",
        )
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(CSV_HEADERS)
    for row in rows:
        writer.writerow(
            [csv_cell(row.get(column, "")) for column in REPORT_COLUMNS[1:]]
        )

    return Response(
        output.getvalue(),
        mimetype="text/csv",
        headers={"Content-Disposition": 'attachment; filename="membership-reports.csv"'},
    )


init_db()

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.getenv("PORT") or 8080), debug=True)
