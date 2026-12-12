"""Parse /level bot replies and maintain per-UID daily likes history."""

import contextlib
import copy
import json
import os
import re
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HISTORY_PATH = ROOT / "data" / "like_history.json"
IST = timezone(timedelta(hours=5, minutes=30))
OPERATIONAL_DAY_START_HOUR = 4  # Operational day resets at 04:00 AM IST


def get_operational_date(dt: datetime | None = None) -> str:
    """Return the operational date (YYYY-MM-DD) in IST where each day starts at 04:00 AM.

    Timestamps before 04:00 AM IST belong to the previous operational day.
    """
    now = (dt or datetime.now(IST)).astimezone(IST)
    return (now - timedelta(hours=OPERATIONAL_DAY_START_HOUR)).date().isoformat()


UID_PATTERN = re.compile(r"(?im)\bUID\s*:\s*(\d+)\b")
LIKES_PATTERN = re.compile(
    r"(?im)^\s*(?:[^\w\n]*\s*)?(?:total\s+|current\s+)?"
    r"likes?\s*(?:count)?\s*[:=\-]\s*([\d][\d,]*)\b"
)
PLAYER_NAME_PATTERN = re.compile(
    r"(?im)^\s*(?:[^\w\n]*\s*)?"
    r"(?:Username|Player Name|Player|Name|IGN|Nick(?:name)?)"
    r"\s*[:=\-]\s*(.+?)\s*$"
)


def extract_uid(reply: str) -> str | None:
    match = UID_PATTERN.search(reply)
    return match.group(1) if match else None


def extract_player_name(reply: str) -> str | None:
    match = PLAYER_NAME_PATTERN.search(reply)
    if match:
        name = match.group(1).strip()
        return name if name else None
    return None


def extract_likes(reply: str) -> int:
    """Require exactly one labeled likes field, ignoring UID and level values."""
    matches = [int(value.replace(",", "")) for value in LIKES_PATTERN.findall(reply)]
    if len(matches) != 1:
        raise ValueError(f"Expected one labeled likes value; found {len(matches)}")
    return matches[0]


def load_history() -> dict:
    if HISTORY_PATH.exists():
        data = json.loads(HISTORY_PATH.read_text(encoding="utf-8"))
    else:
        data = {"timezone": "Asia/Kolkata", "uids": {}}
    rebuild_daily_changes(data)
    return data


SAMPLE_FIELDS = ("likes", "observed_at")
IDENTITY_FIELDS = ("player_name", "telegram_username", "telegram_name")
HOT_HISTORY_DAYS = 7


def normalize_history(data: dict) -> None:
    """Reduce history to durable facts: identity once per UID, likes + time per day."""
    data.pop("daily_totals", None)
    for entry in data.get("uids", {}).values():
        daily = entry.get("daily", {})
        for day in sorted(daily):
            sample = daily[day]
            for field in IDENTITY_FIELDS:
                if sample.get(field) and not entry.get(field):
                    entry[field] = sample[field]
            daily[day] = {field: sample[field] for field in SAMPLE_FIELDS if field in sample}
        entry.pop("previous_recorded_day", None)
        entry.pop("change_from_previous_recorded_day", None)
        if isinstance(entry.get("latest"), dict):
            entry["latest"] = {
                field: entry["latest"][field] for field in SAMPLE_FIELDS if field in entry["latest"]
            }


def rebuild_daily_changes(data: dict) -> None:
    """Decorate the in-memory history; save_history() strips this before writing."""
    data.pop("daily_totals", None)
    for entry in data.get("uids", {}).values():
        daily = entry.get("daily", {})
        previous_day = None
        player_name = entry.get("player_name")
        telegram_name = entry.get("telegram_name")
        telegram_username = entry.get("telegram_username")
        for day in sorted(daily):
            sample = daily[day]
            if player_name:
                sample["player_name"] = player_name
            if telegram_name:
                sample["telegram_name"] = telegram_name
            if telegram_username:
                sample["telegram_username"] = telegram_username
            sample["previous_recorded_day"] = previous_day
            sample["increase_from_previous_recorded_day"] = (
                sample["likes"] - daily[previous_day]["likes"] if previous_day else None
            )
            previous_day = day
        if daily:
            latest_day = max(daily, key=lambda d: daily[d]["observed_at"])
            latest = daily[latest_day]
            entry["latest"] = {
                "likes": latest["likes"],
                "observed_at": latest["observed_at"],
            }
            if player_name or latest.get("player_name"):
                entry["player_name"] = player_name or latest.get("player_name")
                entry["latest"]["player_name"] = entry["player_name"]
            entry["previous_recorded_day"] = latest["previous_recorded_day"]
            entry["change_from_previous_recorded_day"] = latest[
                "increase_from_previous_recorded_day"
            ]


def daily_uid_summary(data: dict, day: str) -> dict:
    summary = {}
    for uid, entry in sorted(data.get("uids", {}).items()):
        if day in entry.get("daily", {}):
            sample = dict(entry["daily"][day])
            if "player_name" not in sample and entry.get("player_name"):
                sample["player_name"] = entry["player_name"]
            if "telegram_username" not in sample and entry.get("telegram_username"):
                sample["telegram_username"] = entry["telegram_username"]
            if "telegram_name" not in sample and entry.get("telegram_name"):
                sample["telegram_name"] = entry["telegram_name"]
            sample["change_from_previous_observation"] = entry.get(
                "change_from_previous_observation"
            )
            summary[uid] = sample
    return summary


def serialize_history(data: dict) -> str:
    """Serialize the slim on-disk form without touching the in-memory decorations."""
    disk = copy.deepcopy(data)
    normalize_history(disk)
    return json.dumps(disk, separators=(",", ":"), ensure_ascii=False) + "\n"


def _archive_path(uid: str) -> Path:
    return ROOT / "data" / "archive" / "like_history" / f"{uid}.jsonl"


def _prune_and_archive(data: dict) -> None:
    """Move samples older than HOT_HISTORY_DAYS to per-UID archives.
    Keeps the last HOT_HISTORY_DAYS plus one baseline sample per UID.
    The window is anchored to the most recent sample in the data, not to today.
    """
    # Find the most recent day across all UIDs
    all_days = []
    for entry in data.get("uids", {}).values():
        all_days.extend(entry.get("daily", {}).keys())
    if not all_days:
        return
    latest_day = max(all_days)
    cutoff = date.fromisoformat(latest_day) - timedelta(days=HOT_HISTORY_DAYS - 1)
    archive_root = ROOT / "data" / "archive" / "like_history"
    archive_root.mkdir(parents=True, exist_ok=True)

    for uid, entry in data.get("uids", {}).items():
        daily = entry.get("daily", {})
        if not daily:
            continue
        days = sorted(daily)
        # Keep days >= cutoff, plus the last day before cutoff (baseline)
        keep_days = {d for d in days if d >= cutoff.isoformat()}
        old_days = [d for d in days if d < cutoff.isoformat()]
        if old_days:
            keep_days.add(old_days[-1])

        # Archive old days (skip if already in archive)
        archive_file = _archive_path(uid)
        existing_archived_days = set()
        if archive_file.exists():
            for line in archive_file.read_text(encoding="utf-8").splitlines():
                with contextlib.suppress(Exception):
                    existing_archived_days.add(json.loads(line)["day"])

        with archive_file.open("a", encoding="utf-8") as af:
            for d in old_days:
                if d in keep_days or d in existing_archived_days:
                    continue
                sample = daily[d]
                af.write(
                    json.dumps(
                        {
                            "day": d,
                            "likes": sample["likes"],
                            "observed_at": sample["observed_at"],
                        },
                        separators=(",", ":"),
                        ensure_ascii=False,
                    )
                    + "\n"
                )

        # Remove archived days from hot
        entry["daily"] = {d: daily[d] for d in days if d in keep_days}


def save_history(data: dict) -> None:
    rebuild_daily_changes(data)
    _prune_and_archive(data)
    HISTORY_PATH.parent.mkdir(parents=True, exist_ok=True)
    temp_path = HISTORY_PATH.with_suffix(".json.tmp")
    temp_path.write_text(serialize_history(data), encoding="utf-8")
    os.replace(temp_path, HISTORY_PATH)


def record_likes(
    uid: str,
    likes: int,
    observed_at: datetime | None = None,
    player_name: str | None = None,
    telegram_username: str | None = None,
    telegram_name: str | None = None,
) -> dict:
    if not re.fullmatch(r"\d+", uid):
        raise ValueError("UID must contain digits only")
    if likes < 0:
        raise ValueError("Likes cannot be negative")
    now = (observed_at or datetime.now(IST)).astimezone(IST)
    day = get_operational_date(now)
    data = load_history()
    entry = data.setdefault("uids", {}).setdefault(uid, {"daily": {}})
    daily = entry.setdefault("daily", {})
    identity_changed = False
    for field, value in (
        ("player_name", player_name),
        ("telegram_username", telegram_username),
        ("telegram_name", telegram_name),
    ):
        if value and entry.get(field) != value:
            entry[field] = value
            identity_changed = True

    existing = daily.get(day)
    if (
        existing
        and datetime.fromisoformat(existing["observed_at"]) >= now
        and existing.get("likes") == likes
    ):
        if identity_changed:
            save_history(data)
        return entry

    prior_observation = entry.get("latest")
    added_since_prev = (likes - prior_observation["likes"]) if prior_observation else None

    sample = {
        "likes": likes,
        "observed_at": now.isoformat(),
    }
    daily[day] = sample
    if not prior_observation or datetime.fromisoformat(prior_observation["observed_at"]) <= now:
        entry["latest"] = {
            "likes": likes,
            "observed_at": now.isoformat(),
        }
        entry["change_from_previous_observation"] = added_since_prev
        if prior_observation:
            entry["previous_likes"] = prior_observation["likes"]

    save_history(data)
    return entry
