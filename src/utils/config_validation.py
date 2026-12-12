"""Read-only validation for the fleet's master JSON configuration."""

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from src.config import get_config_path

CAPTCHA_TYPES = {"all", "math", "button", "none"}
DELAY_PAIRS = (
    ("wait_between_messages_sec_min", "wait_between_messages_sec_max"),
    ("wait_between_rounds_sec_min", "wait_between_rounds_sec_max"),
    ("long_break_duration_sec_min", "long_break_duration_sec_max"),
    ("account_startup_delay_sec_min", "account_startup_delay_sec_max"),
)


def _valid_group(group: Any) -> bool:
    if not isinstance(group, dict):
        return isinstance(group, (int, str)) and bool(str(group).strip())
    if "id" not in group or not isinstance(group["id"], (int, str)):
        return False
    if "active" in group and not isinstance(group["active"], bool):
        return False
    if "solve_captcha" in group and not isinstance(group["solve_captcha"], bool):
        return False
    if group.get("captcha_type", "all") not in CAPTCHA_TYPES:
        return False
    return "ghost_mode" not in group or isinstance(group["ghost_mode"], bool)


def _validate_messages(account: dict[str, Any], prefix: str, errors: list[str]) -> None:
    if "messages" in account and "message" in account:
        errors.append(f"{prefix} defines both 'message' and 'messages'; use one")
    value = account.get("messages", account.get("message"))
    if isinstance(value, str):
        if not value.strip():
            errors.append(f"{prefix} message must not be empty")
    elif isinstance(value, list):
        if not value:
            errors.append(f"{prefix} messages must not be an empty list")
        for index, message in enumerate(value):
            if not isinstance(message, str) or not message.strip():
                errors.append(f"{prefix}.messages[{index}] must be a non-empty string")
    else:
        errors.append(f"{prefix} must define a non-empty 'message' or 'messages'")


def _validate_group_list(groups: Any, prefix: str, errors: list[str]) -> None:
    if not isinstance(groups, list) or not groups:
        errors.append(f"{prefix} must be a non-empty list")
        return
    for index, group in enumerate(groups):
        if not _valid_group(group):
            errors.append(f"{prefix}[{index}] has an invalid group definition")


def _validate_delays(settings: Any, prefix: str, errors: list[str]) -> None:
    if not isinstance(settings, dict):
        errors.append(f"{prefix} must be an object")
        return
    for key, value in settings.items():
        if (
            key.endswith("_min") or key.endswith("_max") or key.endswith("_seconds")
        ) and (isinstance(value, bool) or not isinstance(value, (int, float)) or value < 0):
            errors.append(f"{prefix}.{key} must be a non-negative number")
    for lower, upper in DELAY_PAIRS:
        if lower in settings and upper in settings and settings[lower] > settings[upper]:
            errors.append(f"{prefix}.{lower} must not exceed {upper}")
    typing = settings.get("show_typing_status")
    if typing is not None and not isinstance(typing, bool):
        errors.append(f"{prefix}.show_typing_status must be a boolean")


def validate_master_config(config: Any) -> list[str]:
    """Return actionable configuration errors; does not inspect sessions or connect."""
    if not isinstance(config, dict):
        return ["configuration root must be a JSON object"]
    jobs = config.get("jobs")
    if not isinstance(jobs, dict) or not jobs:
        return ["configuration must contain a non-empty jobs object"]

    errors: list[str] = []
    for job_name, job in jobs.items():
        prefix = f"jobs.{job_name}"
        if not isinstance(job_name, str) or not job_name.strip():
            errors.append("job names must be non-empty strings")
            continue
        if not isinstance(job, dict):
            errors.append(f"{prefix} must be an object")
            continue

        if job.get("type") == "report":
            uids = job.get("uids")
            if not isinstance(uids, list) or not uids:
                errors.append(f"{prefix}.uids must be a non-empty list")
            elif any(not isinstance(uid, (str, int)) or not str(uid).isdigit() for uid in uids):
                errors.append(f"{prefix}.uids must contain digits-only IDs")
            if not isinstance(job.get("sender_account"), str) or not job["sender_account"].strip():
                errors.append(f"{prefix}.sender_account must be a non-empty string")
            if "groups" in job:
                _validate_group_list(job["groups"], f"{prefix}.groups", errors)
            continue

        _validate_group_list(job.get("groups"), f"{prefix}.groups", errors)
        accounts = job.get("accounts")
        if not isinstance(accounts, list) or not accounts:
            errors.append(f"{prefix}.accounts must be a non-empty list")
        else:
            for index, account in enumerate(accounts):
                account_prefix = f"{prefix}.accounts[{index}]"
                if not isinstance(account, dict):
                    errors.append(f"{account_prefix} must be an object")
                    continue
                for required in ("name", "session"):
                    if not isinstance(account.get(required), str) or not account[required].strip():
                        errors.append(f"{account_prefix}.{required} must be a non-empty string")
                if "active" in account and not isinstance(account["active"], bool):
                    errors.append(f"{account_prefix}.active must be a boolean")
                _validate_messages(account, account_prefix, errors)

        repeat = job.get("repeat_count", 1)
        if isinstance(repeat, bool) or not isinstance(repeat, int) or repeat < 1:
            errors.append(f"{prefix}.repeat_count must be a positive integer")
        if "humanization_settings" in job:
            _validate_delays(
                job["humanization_settings"], f"{prefix}.humanization_settings", errors
            )
    return errors


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        description="Check master_config.json without connecting to Telegram"
    )
    parser.add_argument(
        "config",
        nargs="?",
        default=str(get_config_path("master_config.json")),
        help="Path to master configuration JSON",
    )
    args = parser.parse_args(argv)
    try:
        config = json.loads(Path(args.config).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        print(f"Config validation could not read input: {error}", file=sys.stderr)
        raise SystemExit(2) from error
    errors = validate_master_config(config)
    if errors:
        print("Master config validation failed:")
        for error in errors:
            print(f"- {error}")
        raise SystemExit(1)
    print(f"Master config valid: {len(config['jobs'])} jobs checked.")


if __name__ == "__main__":
    main()
