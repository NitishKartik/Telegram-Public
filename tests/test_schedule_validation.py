import json
import tempfile
import unittest
from pathlib import Path

from src.utils.schedule_validation import (
    find_schedule_overlaps,
    validate_schedule_data,
)


class ScheduleValidationTests(unittest.TestCase):
    def test_accepts_known_schedule_jobs(self):
        schedule = {
            "timezone": "Asia/Kolkata",
            "jobs": [
                {
                    "id": "morning",
                    "title": "Morning",
                    "cron": "15 4,7 * * *",
                    "config_job": "info_bot",
                    "enabled": True,
                }
            ],
        }
        config = {"jobs": {"info_bot": {}}}

        self.assertEqual(validate_schedule_data(schedule, config), [])

    def test_reports_invalid_cron_and_unknown_config_job(self):
        schedule = {
            "timezone": "Asia/Kolkata",
            "jobs": [
                {
                    "id": "broken",
                    "title": "Broken",
                    "cron": "70 4 * * *",
                    "config_job": "missing",
                    "enabled": True,
                }
            ],
        }
        config = {"jobs": {}}

        errors = validate_schedule_data(schedule, config)

        self.assertTrue(any("cron" in error.lower() for error in errors))
        self.assertTrue(any("missing" in error for error in errors))

    def test_cli_exits_nonzero_for_invalid_schedule_file(self):
        from src.utils.schedule_validation import main

        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            schedule_path = root / "schedule.json"
            config_path = root / "config.json"
            schedule_path.write_text(
                json.dumps(
                    {
                        "timezone": "Asia/Kolkata",
                        "jobs": [
                            {
                                "id": "bad",
                                "title": "Bad",
                                "cron": "bad",
                                "config_job": "missing",
                                "enabled": True,
                            }
                        ],
                    }
                ),
                encoding="utf-8",
            )
            config_path.write_text(json.dumps({"jobs": {}}), encoding="utf-8")

            with self.assertRaises(SystemExit) as raised:
                main([str(schedule_path), str(config_path)])

        self.assertEqual(raised.exception.code, 1)

    def test_overlap_checker_warns_when_enabled_crons_share_a_time(self):
        jobs = [
            {"id": "first", "title": "First", "cron": "15 4,7 * * *", "enabled": True},
            {"id": "second", "title": "Second", "cron": "15 7,9 * * *", "enabled": True},
        ]

        overlaps = find_schedule_overlaps(jobs)

        self.assertEqual(len(overlaps), 1)
        self.assertIn("First", overlaps[0])
        self.assertIn("Second", overlaps[0])
        self.assertIn("07:15", overlaps[0])

    def test_overlap_checker_ignores_disabled_jobs(self):
        jobs = [
            {"id": "active", "title": "Active", "cron": "15 4 * * *", "enabled": True},
            {"id": "disabled", "title": "Disabled", "cron": "15 4 * * *", "enabled": False},
        ]

        self.assertEqual(find_schedule_overlaps(jobs), [])

    def test_overlap_report_includes_accounts_sharing_sessions(self):
        jobs = [
            {
                "id": "first",
                "title": "First",
                "cron": "15 4 * * *",
                "config_job": "job_a",
                "enabled": True,
            },
            {
                "id": "second",
                "title": "Second",
                "cron": "15 4 * * *",
                "config_job": "job_b",
                "enabled": True,
            },
        ]
        config = {
            "jobs": {
                "job_a": {"accounts": [{"session": "alice"}, {"session": "bob"}]},
                "job_b": {"accounts": [{"session": "alice"}]},
            }
        }

        overlaps = find_schedule_overlaps(jobs, config)

        self.assertEqual(len(overlaps), 1)
        self.assertIn("shared sessions: alice", overlaps[0])


if __name__ == "__main__":
    unittest.main()
