import unittest

import app as attendance_app


REQUIRED_SELECTS = ("zone", "region", "division")
REQUIRED_INTEGERS = (
    "total_pastors",
    "workers_brothers",
    "workers_sisters",
)
OPTIONAL_INTEGERS = (
    "campus_brothers",
    "campus_sisters",
    "children_boys",
    "children_girls",
    "online_male",
    "online_female",
)


def required_payload():
    payload = {
        "zone": "Greater Accra Zone",
        "region": "Kasoa",
        "division": "Weija",
        "institution_name": "Alpha University",
    }
    payload.update({name: "1" for name in REQUIRED_INTEGERS})
    return payload


class ValidationTests(unittest.TestCase):
    def test_optional_fields_may_be_blank_and_default_to_zero(self):
        payload = required_payload()
        payload.update({name: "" for name in OPTIONAL_INTEGERS})

        values, errors = attendance_app.validate(payload)

        self.assertEqual(errors, {})
        for name in OPTIONAL_INTEGERS:
            self.assertEqual(values[name], 0)

    def test_optional_field_still_rejects_non_numeric_input(self):
        payload = required_payload()
        payload["campus_brothers"] = "twelve"

        _, errors = attendance_app.validate(payload)

        self.assertIn("campus_brothers", errors)

    def test_removed_fields_are_rejected_as_unknown_extras(self):
        for name in ("total_locations", "adults_male", "youths_female", "ypf_male"):
            with self.subTest(field=name):
                _, errors = attendance_app.validate(
                    dict(required_payload(), **{name: "1"})
                )
                self.assertIn(name, errors)

    def test_legacy_campus_keys_are_ignored(self):
        payload = dict(required_payload(), campus_male="10", campus_female="20")

        values, errors = attendance_app.validate(payload)

        self.assertEqual(errors, {})
        self.assertNotIn("campus_male", values)
        self.assertNotIn("campus_female", values)

    def test_institution_name_accepts_letters_and_spaces(self):
        payload = required_payload()
        payload["institution_name"] = "  Alpha University  "

        values, errors = attendance_app.validate(payload)

        self.assertEqual(errors, {})
        self.assertEqual(values["institution_name"], "Alpha University")

    def test_institution_name_rejects_numbers_and_symbols(self):
        for value in ("Alpha2", "Alpha-University", "St. John's", "Alpha_University"):
            with self.subTest(value=value):
                payload = required_payload()
                payload["institution_name"] = value

                _, errors = attendance_app.validate(payload)

                self.assertIn("institution_name", errors)

    def test_institution_name_rejects_empty_and_too_long(self):
        for value in ("", "   ", "A" * 151):
            with self.subTest(value=value):
                payload = required_payload()
                payload["institution_name"] = value

                _, errors = attendance_app.validate(payload)

                self.assertIn("institution_name", errors)

    def test_every_required_field_is_still_enforced(self):
        for name in REQUIRED_SELECTS + REQUIRED_INTEGERS:
            with self.subTest(field=name):
                payload = required_payload()
                payload.pop(name, None)

                _, errors = attendance_app.validate(payload)

                self.assertIn(name, errors)

    def test_rendered_form_shows_seven_required_fields(self):
        html = attendance_app.app.test_client().get("/").get_data(as_text=True)

        self.assertIn("0 / 7", html)
        self.assertNotIn(
            '<span class="online-title">Online attendees <span class="req"',
            html,
        )

    def test_rendered_form_has_hidden_submit_progress_bar(self):
        html = attendance_app.app.test_client().get("/").get_data(as_text=True)

        self.assertIn('id="submitProgress"', html)
        self.assertIn('class="submit-progress"', html)
        self.assertIn('aria-label="Saving report"', html)
        self.assertIn('class="submit-progress-track"', html)
        self.assertIn('class="submit-progress-fill"', html)
        self.assertIn('id="submitProgress" class="submit-progress" role="status" aria-label="Saving report" hidden', html)

    def test_insert_sql_matches_the_payload_shape(self):
        self.assertEqual(
            attendance_app.INSERT_SQL.count("%s"),
            len(attendance_app.ALL_FIELDS) + 1,
        )

    def test_campus_fields_are_not_required_or_accepted(self):
        payload = required_payload()
        values, errors = attendance_app.validate(payload)

        self.assertEqual(errors, {})
        self.assertNotIn("campus_male", values)
        self.assertNotIn("campus_female", values)

        values, errors = attendance_app.validate(
            dict(payload, campus_male="10", campus_female="20")
        )

        self.assertEqual(errors, {})
        self.assertNotIn("campus_male", values)
        self.assertNotIn("campus_female", values)

    def test_rendered_form_has_separate_workers_fields(self):
        html = attendance_app.app.test_client().get("/").get_data(as_text=True)

        self.assertIn('name="workers_brothers"', html)
        self.assertIn('name="workers_sisters"', html)
        self.assertNotIn('name="total_workers"', html)
        self.assertIn("Church workers", html)
        self.assertNotIn("Brothers and sisters", html)

    def test_rendered_form_has_institution_name_input(self):
        html = attendance_app.app.test_client().get("/").get_data(as_text=True)

        self.assertIn("Name of Institution", html)
        self.assertIn('data-field="institution_name"', html)
        self.assertIn('name="institution_name"', html)
        self.assertIn('pattern="[A-Za-z ]+"', html)
        self.assertIn('maxlength="150"', html)

    def test_rendered_form_uses_membership_heading(self):
        html = attendance_app.app.test_client().get("/").get_data(as_text=True)

        self.assertIn("Membership", html)
        self.assertNotIn("Church attendance", html)

    def test_rendered_form_has_no_optional_inscription(self):
        html = attendance_app.app.test_client().get("/").get_data(as_text=True).lower()

        self.assertNotIn("optional", html)
        self.assertNotIn("may be left blank", html)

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


if __name__ == "__main__":
    unittest.main()
