import unittest
from unittest.mock import MagicMock, patch

import app as attendance_app


LEGACY_COLUMNS = {
    "id", "zone", "region", "division", "total_locations", "total_pastors",
    "total_workers", "adults_male", "adults_female", "youths_male",
    "youths_female", "ypf_male", "ypf_female", "campus_male", "campus_female",
    "children_boys", "children_girls", "online_male", "online_female",
    "reporting_date", "submitted_at",
}

CURRENT_COLUMNS = {
    "id", "zone", "region", "division", "institution_name", "total_pastors",
    "workers_brothers", "workers_sisters", "campus_brothers", "campus_sisters",
    "children_boys", "children_girls", "online_male", "online_female",
    "reporting_date", "submitted_at",
}


def connection_for(columns):
    connection = MagicMock()
    cursor = connection.cursor.return_value
    cursor.fetchall.return_value = [(name,) for name in columns]
    return connection, cursor


class MigrationTests(unittest.TestCase):
    def test_migration_drops_removed_columns_and_renames_campus(self):
        connection, cursor = connection_for(LEGACY_COLUMNS)

        with patch.object(attendance_app, "get_connection", return_value=connection):
            attendance_app.init_db()

        statements = [call.args[0] for call in cursor.execute.call_args_list]
        for column in (
            "total_locations", "adults_male", "adults_female", "youths_male",
            "youths_female", "ypf_male", "ypf_female",
        ):
            with self.subTest(column=column):
                self.assertTrue(
                    any(f"DROP COLUMN {column}" in statement for statement in statements)
                )
        self.assertTrue(
            any("CHANGE COLUMN campus_male campus_brothers" in s for s in statements)
        )
        self.assertTrue(
            any("CHANGE COLUMN campus_female campus_sisters" in s for s in statements)
        )
        connection.commit.assert_called_once()

    def test_migration_splits_total_workers_into_brothers_and_sisters(self):
        connection, cursor = connection_for(LEGACY_COLUMNS)

        with patch.object(attendance_app, "get_connection", return_value=connection):
            attendance_app.init_db()

        statements = [call.args[0] for call in cursor.execute.call_args_list]
        self.assertTrue(
            any("ADD COLUMN workers_brothers" in s for s in statements)
        )
        self.assertTrue(
            any("ADD COLUMN workers_sisters" in s for s in statements)
        )
        self.assertTrue(
            any("DROP COLUMN total_workers" in s for s in statements)
        )

    def test_migration_adds_institution_name_when_missing(self):
        connection, cursor = connection_for(CURRENT_COLUMNS - {"institution_name"})

        with patch.object(attendance_app, "get_connection", return_value=connection):
            attendance_app.init_db()

        statements = [call.args[0] for call in cursor.execute.call_args_list]
        self.assertTrue(
            any("ADD COLUMN institution_name VARCHAR(150)" in s for s in statements)
        )

    def test_migration_is_noop_when_schema_is_current(self):
        connection, cursor = connection_for(CURRENT_COLUMNS)

        with patch.object(attendance_app, "get_connection", return_value=connection):
            attendance_app.init_db()

        statements = [call.args[0] for call in cursor.execute.call_args_list]
        self.assertFalse(
            any("ALTER TABLE attendance_reports" in statement for statement in statements)
        )

    def test_migration_failure_does_not_raise(self):
        connection, cursor = connection_for(LEGACY_COLUMNS)
        cursor.execute.side_effect = RuntimeError("offline")

        with patch.object(attendance_app, "get_connection", return_value=connection):
            attendance_app.init_db()  # must return without raising


if __name__ == "__main__":
    unittest.main()
