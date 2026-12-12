import json
import tempfile
import unittest
from pathlib import Path

from src.utils.config_validation import validate_master_config


class MasterConfigValidationTests(unittest.TestCase):
    def test_current_master_config_is_valid(self):
        config_path = Path(__file__).resolve().parents[1] / "config" / "master_config.json"
        config = json.loads(config_path.read_text(encoding="utf-8"))
        self.assertEqual(validate_master_config(config), [])

    def test_reports_missing_session_and_empty_message(self):
        config = {
            "jobs": {
                "job": {
                    "groups": [{"id": -100123, "active": True}],
                    "accounts": [
                        {"name": "account", "session": "session", "message": " "}
                    ],
                }
            }
        }
        errors = validate_master_config(config)
        self.assertTrue(any("message must not be empty" in error for error in errors))

    def test_reports_invalid_timing_bounds_and_captcha_type(self):
        config = {
            "jobs": {
                "job": {
                    "groups": [{"id": "@target", "captcha_type": "unknown"}],
                    "accounts": [{"name": "a", "session": "a", "messages": ["/start"]}],
                    "humanization_settings": {
                        "wait_between_messages_sec_min": 20,
                        "wait_between_messages_sec_max": 10,
                    },
                }
            }
        }
        errors = validate_master_config(config)
        self.assertTrue(any("invalid group definition" in error for error in errors))
        self.assertTrue(any("must not exceed" in error for error in errors))

    def test_reports_non_boolean_ghost_mode(self):
        config = {
            "jobs": {
                "job": {
                    "groups": [{"id": "@target", "ghost_mode": "yes"}],
                    "accounts": [{"name": "a", "session": "a", "message": "/start"}],
                }
            }
        }

        errors = validate_master_config(config)

        self.assertTrue(any("invalid group definition" in error for error in errors))

    def test_reports_report_job_with_invalid_uid(self):
        config = {
            "jobs": {
                "report": {
                    "type": "report",
                    "uids": ["12x"],
                    "sender_account": " ",
                }
            }
        }
        errors = validate_master_config(config)
        self.assertTrue(any("digits-only" in error for error in errors))
        self.assertTrue(any("sender_account" in error for error in errors))

    def test_cli_returns_nonzero_for_invalid_config(self):
        from src.utils.config_validation import main

        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "config.json"
            path.write_text(json.dumps({"jobs": {}}), encoding="utf-8")
            with self.assertRaises(SystemExit) as raised:
                main([str(path)])
        self.assertEqual(raised.exception.code, 1)


if __name__ == "__main__":
    unittest.main()
