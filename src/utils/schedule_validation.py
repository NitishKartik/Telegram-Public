"""Validate the human-maintained cron schedule snapshot against fleet config."""

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

from src.config import PROJECT_ROOT

CRON_FIELD_RANGES = ((0, 59), (0, 23), (1, 31), (1, 12), (0, 7))
CRON_FIELD_NAMES = ("minute", "hour", "day of month", "month", "day of week")
CRON_TOKEN = re.compile(r"^(?:\*|\d+)(?:-\d+)?(?:/\d+)?$")


def _valid_cron_field(field: str, minimum: int, maximum: int) -> bool:
    for item in field.split(","):
        if not item:
            return False
        base, slash, step = item.partition("/")
        if slash and (not step.isdigit() or int(step) < 1):
            return False
        if not CRON_TOKEN.fullmatch(item):
            return False
        if base == "*":
            continue
        start, hyphen, end = base.partition("-")
        if not start.isdigit() or (hyphen and not end.isdigit()):
            return False
        first = int(start)
        last = int(end) if hyphen else first
        if first < minimum or last > maximum or first > last:
            return False
    return True


def _valid_cron(expression: str) -> bool:
    fields = expression.split()
    return len(fields) == 5 and all(
        _valid_cron_field(field, low, high)
        for field, (low, high) in zip(fields, CRON_FIELD_RANGES, strict=True)
    )


def _cron_values(field: str, minimum: int, maximum: int) -> set[int]:
    values: set[int] = set()
    for item in field.split(","):
        base, _, raw_step = item.partition("/")
        step = int(raw_step) if raw_step else 1
        if base == "*":
            start, end = minimum, maximum
        elif "-" in base:
            raw_start, raw_end = base.split("-", maxsplit=1)
            start, end = int(raw_start), int(raw_end)
        else:
            start = end = int(base)
        values.update(range(start, end + 1, step))
    return values


def find_schedule_overlaps(
    jobs: list[dict[str, Any]], config: dict[str, Any] | None = None
) -> list[str]:
    """Find enabled jobs sharing minute/hour values; results are advisory."""
    valid_jobs = [
        job
        for job in jobs
        if isinstance(job, dict)
        and job.get("enabled") is True
        and isinstance(job.get("cron"), str)
        and _valid_cron(job["cron"])
    ]
    overlaps: list[str] = []
    for index, first in enumerate(valid_jobs):
        first_fields = first["cron"].split()
        first_minutes = _cron_values(first_fields[0], *CRON_FIELD_RANGES[0])
        first_hours = _cron_values(first_fields[1], *CRON_FIELD_RANGES[1])
        for second in valid_jobs[index + 1 :]:
            second_fields = second["cron"].split()
            common_minutes = first_minutes & _cron_values(
                second_fields[0], *CRON_FIELD_RANGES[0]
            )
            common_hours = first_hours & _cron_values(
                second_fields[1], *CRON_FIELD_RANGES[1]
            )
            if common_minutes and common_hours:
                times = [
                    f"{hour:02d}:{minute:02d}"
                    for hour in sorted(common_hours)
                    for minute in sorted(common_minutes)
                ]
                message = (
                    f"{first.get('title', first.get('id'))!r} and "
                    f"{second.get('title', second.get('id'))!r} share time(s): "
                    f"{', '.join(times)} IST (date fields not compared)"
                )
                if config is not None:
                    configured_jobs = config.get("jobs", {})
                    first_config = configured_jobs.get(first.get("config_job"), {})
                    second_config = configured_jobs.get(second.get("config_job"), {})
                    first_sessions = {
                        account.get("session")
                        for account in first_config.get("accounts", [])
                        if isinstance(account, dict) and account.get("active", True)
                    }
                    second_sessions = {
                        account.get("session")
                        for account in second_config.get("accounts", [])
                        if isinstance(account, dict) and account.get("active", True)
                    }
                    shared = sorted(first_sessions & second_sessions)
                    if shared:
                        message += f"; shared sessions: {', '.join(shared)}"
                overlaps.append(message)
    return overlaps


def validate_schedule_data(schedule: dict[str, Any], config: dict[str, Any]) -> list[str]:
    """Return validation errors; an empty list means the files are consistent."""
    errors: list[str] = []
    if schedule.get("timezone") != "Asia/Kolkata":
        errors.append("timezone must be Asia/Kolkata")
    jobs = schedule.get("jobs")
    if not isinstance(jobs, list):
        return errors + ["jobs must be a list"]

    configured_jobs = config.get("jobs")
    if not isinstance(configured_jobs, dict):
        return errors + ["master config must contain a jobs object"]

    seen_ids: set[str] = set()
    for index, job in enumerate(jobs):
        prefix = f"jobs[{index}]"
        if not isinstance(job, dict):
            errors.append(f"{prefix} must be an object")
            continue
        job_id = job.get("id")
        if not isinstance(job_id, str) or not job_id.strip():
            errors.append(f"{prefix}.id must be a non-empty string")
        elif job_id in seen_ids:
            errors.append(f"{prefix}.id duplicates {job_id!r}")
        else:
            seen_ids.add(job_id)

        title = job.get("title")
        if not isinstance(title, str) or not title.strip():
            errors.append(f"{prefix}.title must be a non-empty string")

        cron = job.get("cron")
        if not isinstance(cron, str) or not _valid_cron(cron):
            errors.append(f"{prefix}.cron must be a valid five-field cron expression")

        config_job = job.get("config_job")
        if not isinstance(config_job, str) or config_job not in configured_jobs:
            errors.append(f"{prefix}.config_job {config_job!r} is not in master_config jobs")

        if not isinstance(job.get("enabled"), bool):
            errors.append(f"{prefix}.enabled must be a boolean")

    return errors


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Validate cron schedule snapshot against config")
    parser.add_argument(
        "schedule",
        nargs="?",
        default=str(PROJECT_ROOT / "config" / "schedule.json"),
        help="Path to schedule JSON",
    )
    parser.add_argument(
        "config",
        nargs="?",
        default=str(PROJECT_ROOT / "config" / "master_config.json"),
        help="Path to master config JSON",
    )
    args = parser.parse_args(argv)
    try:
        schedule = json.loads(Path(args.schedule).read_text(encoding="utf-8"))
        config = json.loads(Path(args.config).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        print(f"Schedule validation could not read input: {error}", file=sys.stderr)
        raise SystemExit(2) from error

    errors = validate_schedule_data(schedule, config)
    if errors:
        print("Schedule validation failed:")
        for error in errors:
            print(f"- {error}")
        raise SystemExit(1)
    overlaps = find_schedule_overlaps(schedule["jobs"], config)
    for overlap in overlaps:
        print(f"Warning: possible schedule overlap: {overlap}")
    print(f"Schedule valid: {len(schedule['jobs'])} jobs reference configured jobs.")


if __name__ == "__main__":
    main()
