import asyncio
import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from src import config as app_config
from src.core import like_history, like_report
from telethon.crypto import AuthKey
from telethon.sessions import StringSession


def make_dummy_string_session() -> str:
    session = StringSession()
    session.set_dc(1, "149.154.175.53", 443)
    session.auth_key = AuthKey(b"\x01" * 256)
    return session.save()


def sample(likes, day):
    return {"likes": likes, "observed_at": f"{day}T03:35:00+05:30"}


class LikeReportTests(unittest.TestCase):
    def test_baseline_is_not_zero_growth(self):
        report = like_report.build_report(
            {"uids": {"123": {"daily": {"2026-11-09": sample(100, "2026-11-09")}}}}, "2026-11-09"
        )
        self.assertEqual(report["uids"]["123"]["status"], "baseline")
        self.assertIsNone(report["uids"]["123"]["daily_increase"])

    def test_latest_same_day_value_is_compared_per_uid(self):
        history = {
            "uids": {
                "123": {
                    "daily": {
                        "2026-11-08": sample(100, "2026-11-08"),
                        "2026-11-09": sample(110, "2026-11-09"),
                    }
                },
                "456": {
                    "daily": {
                        "2026-11-08": sample(50, "2026-11-08"),
                        "2026-11-09": sample(48, "2026-11-09"),
                    }
                },
            }
        }
        history["uids"]["123"]["daily"]["2026-11-09"] = sample(125, "2026-11-09")
        rows = like_report.build_report(history, "2026-11-09")["uids"]
        self.assertEqual(rows["123"]["daily_increase"], 25)
        self.assertEqual(rows["456"]["daily_increase"], -2)

    def test_filtered_report_target_uids(self):
        history = {
            "uids": {
                "123": {"daily": {"2026-11-09": sample(100, "2026-11-09")}},
                "456": {"daily": {"2026-11-09": sample(50, "2026-11-09")}},
            }
        }
        report = like_report.build_report(history, "2026-11-09", target_uids=["123"])
        self.assertIn("123", report["uids"])
        self.assertNotIn("456", report["uids"])

    def test_gap_is_not_reported_as_single_day_growth(self):
        report = like_report.build_report(
            {
                "uids": {
                    "123": {
                        "daily": {
                            "2026-11-06": sample(100, "2026-11-06"),
                            "2026-11-09": sample(130, "2026-11-09"),
                        }
                    }
                }
            },
            "2026-11-09",
        )
        row = report["uids"]["123"]
        self.assertEqual(row["status"], "gap")
        self.assertEqual(row["comparison_days"], 3)
        self.assertEqual(row["increase_since_previous_record"], 30)
        self.assertIsNone(row["daily_increase"])
        self.assertIn("+30 over 3 days", like_report.render_markdown(report))

    def test_uid_without_current_observation_remains_in_report(self):
        row = like_report.build_report(
            {
                "uids": {
                    "123": {
                        "daily": {
                            "2026-11-08": sample(100, "2026-11-08"),
                        }
                    }
                }
            },
            "2026-11-09",
        )["uids"]["123"]
        self.assertEqual(row["status"], "missing_today")
        self.assertIsNone(row["likes"])
        self.assertEqual(row["previous_likes"], 100)
        self.assertIsNone(row["increase_since_previous_record"])

    def test_generation_preserves_history_and_writes_summary(self):
        test_root = Path(__file__).resolve().parent
        with tempfile.TemporaryDirectory(dir=test_root) as temp:
            work = Path(temp).resolve()
            self.assertTrue(work.is_relative_to(test_root))
            history_path = work / "history.json"
            contents = json.dumps(
                {
                    "uids": {
                        "123": {
                            "daily": {
                                "2026-11-09": sample(100, "2026-11-09"),
                            }
                        }
                    }
                }
            )
            history_path.write_text(contents, encoding="utf-8")
            summary_path = work / "summary.md"
            with (
                patch.object(like_history, "HISTORY_PATH", history_path),
                patch.dict("os.environ", {"GITHUB_STEP_SUMMARY": str(summary_path)}),
                contextlib.redirect_stdout(io.StringIO()),
            ):
                like_report.generate_report({"output_dir": str(work)}, "2026-11-09")
            self.assertEqual(history_path.read_text(encoding="utf-8"), contents)
            self.assertTrue((work / "like_report_2026-11-09.json").is_file())
            self.assertTrue((work / "like_report_2026-11-09.md").is_file())
            summary_content = summary_path.read_text(encoding="utf-8")
            self.assertIn("| 123 |", summary_content)
            self.assertIn("100", summary_content)

    def test_render_telegram_message_card_view(self):
        report = like_report.build_report(
            {
                "uids": {
                    "1852353345": {
                        "player_name": "Ƙᴀɪᴅɪ⁷⁸⁶",
                        "telegram_username": "@nitish1201",
                        "telegram_name": "Nitish Kartik",
                        "daily": {
                            "2026-11-08": sample(126066, "2026-11-08"),
                            "2026-11-09": sample(126181, "2026-11-09"),
                        },
                    }
                }
            },
            "2026-11-09",
        )
        msg = like_report.render_telegram_message(report)
        self.assertIn("LIKE INFORMATION REPORT • 2026-11-09 • ", msg)
        self.assertIn("──────────────────────────────", msg)
        self.assertIn("┌ Like Info", msg)
        self.assertIn("├─ UID: 1852353345", msg)
        self.assertIn("├─ Nickname: Ƙᴀɪᴅɪ⁷⁸⁶", msg)
        self.assertIn("├─ Last Fetched Likes: 126,066", msg)
        self.assertIn("├─ Latest Fetched Likes: 126,181", msg)
        self.assertIn("├─ Added Likes Today: +115", msg)
        self.assertIn("├─ Current Total Likes: 126,181", msg)
        self.assertIn('└─ User: <a href="https://t.me/nitish1201">Nitish Kartik</a>', msg)
        messages = like_report.render_telegram_messages(report)
        self.assertEqual(len(messages), 1)
        self.assertIn('└─ User: <a href="https://t.me/nitish1201">Nitish Kartik</a>', messages[0])

    def test_resolve_and_load_string_session_case_insensitive(self):
        test_root = Path(__file__).resolve().parent
        with tempfile.TemporaryDirectory(dir=test_root) as temp:
            root = Path(temp)
            session_dir = root / "Session"
            session_dir.mkdir(parents=True, exist_ok=True)
            valid_session_str = make_dummy_string_session()
            (session_dir / "nitish1.txt").write_text(valid_session_str + "\n", encoding="utf-8")
            (session_dir / "nitish1.session").write_text("legacy", encoding="utf-8")

            with patch.object(app_config, "PROJECT_ROOT", root):
                resolved = app_config.resolve_session_path("Nitish1", prefer_yogesh_anytime=True)
                self.assertEqual(resolved.name, "nitish1.txt")
                loaded = app_config.load_telethon_session(resolved)
                self.assertIsInstance(loaded, StringSession)
                self.assertEqual(loaded.save(), valid_session_str)

    def test_send_report_telegram_uses_string_session_txt(self):
        test_root = Path(__file__).resolve().parent
        with tempfile.TemporaryDirectory(dir=test_root) as temp:
            root = Path(temp)
            session_dir = root / "Session"
            session_dir.mkdir(parents=True, exist_ok=True)
            valid_session_str = make_dummy_string_session()
            (session_dir / "nitish1.txt").write_text(valid_session_str, encoding="utf-8")

            captured = {}

            class FakeClient:
                def __init__(self, session, api_id, api_hash):
                    captured["session"] = session
                    captured["api_id"] = api_id
                    captured["api_hash"] = api_hash
                    captured["sent"] = []

                async def __aenter__(self):
                    return self

                async def __aexit__(self, exc_type, exc, tb):
                    return False

                async def is_user_authorized(self):
                    return True

                async def send_message(self, gid, text, **kwargs):
                    captured["sent"].append((gid, text, kwargs))
                    return SimpleNamespace(id=101)

            report = {
                "date": "2026-11-26",
                "generated_at": "2026-11-26T05:25:00+05:30",
                "uids": {
                    "2876365011": {
                        "player_name": "Mayank",
                        "likes": 10324,
                        "previous_likes": 10210,
                        "daily_increase": 114,
                    }
                },
            }
            settings = {
                "sender_account": "Nitish1",
                "groups": [{"id": -1003451378152, "active": True}],
            }

            with (
                patch.object(app_config, "PROJECT_ROOT", root),
                patch.object(app_config, "API_ID", 12345),
                patch.object(app_config, "API_HASH", "hash"),
                patch("telethon.TelegramClient", FakeClient),
                contextlib.redirect_stdout(io.StringIO()),
            ):
                sent_ids = asyncio.run(
                    like_report.send_report_telegram(report, settings, force=True)
                )

            self.assertEqual(sent_ids, [101])
            self.assertIsInstance(captured["session"], StringSession)
            self.assertEqual(captured["session"].save(), valid_session_str)
            self.assertEqual(captured["sent"][0][0], -1003451378152)


if __name__ == "__main__":
    unittest.main()


class ReportOrderingTests(unittest.TestCase):
    def test_target_order_is_preserved_and_missing_uid_is_listed(self):
        history = {
            "uids": {
                "111": {"daily": {"2026-11-09": sample(10, "2026-11-09")}},
                "222": {"daily": {"2026-11-09": sample(20, "2026-11-09")}},
            }
        }
        report = like_report.build_report(history, "2026-11-09", target_uids=["222", "333", "111"])
        self.assertEqual(list(report["uids"]), ["222", "333", "111"])
        self.assertEqual(report["uids"]["333"]["status"], "missing_today")
        self.assertIsNone(report["uids"]["333"]["likes"])
