"""Read saved likes history and produce a separate daily report for every UID."""

import asyncio
import html
import json
import os
import re
from datetime import date, datetime
from pathlib import Path

from src.core import like_history


def build_report(history: dict, day: str, target_uids: list[str] | None = None) -> dict:
    """Compare each UID's observation with its latest earlier recorded date.

    When ``target_uids`` is given, rows follow that exact order (so a UID can be
    placed last for the Telegram layout) and configured UIDs that have no saved
    history yet are still listed, flagged as ``missing_today``.
    """
    report_date = date.fromisoformat(day)
    rows = {}
    known = history.get("uids", {})
    if target_uids:
        uids_to_process = [(uid, known.get(uid)) for uid in target_uids]
    else:
        uids_to_process = sorted(known.items())

    for uid, entry in uids_to_process:
        if entry is None:
            rows[uid] = {
                "player_name": "—",
                "telegram_username": "—",
                "telegram_name": None,
                "likes": None,
                "observed_at": None,
                "previous_recorded_day": None,
                "previous_likes": None,
                "last_fetched_likes": None,
                "increase_since_previous_record": None,
                "comparison_days": None,
                "daily_increase": None,
                "status": "missing_today",
            }
            continue
        daily = entry.get("daily", {})
        current = daily.get(day)
        prior_dates = [candidate for candidate in daily if candidate < day]
        prior_day = max(prior_dates) if prior_dates else None
        prior = daily[prior_day] if prior_day else None
        interval = (report_date - date.fromisoformat(prior_day)).days if prior_day else None
        increase = current["likes"] - prior["likes"] if current and prior else None
        if current is None:
            status = "missing_today"
        elif prior is None:
            status = "baseline"
        elif interval == 1:
            status = "compared"
        else:
            status = "gap"
        rows[uid] = {
            "player_name": entry.get("player_name")
            or (current.get("player_name") if current else None)
            or "—",
            "telegram_username": entry.get("telegram_username")
            or (current.get("telegram_username") if current else None)
            or "—",
            "telegram_name": entry.get("telegram_name")
            or (current.get("telegram_name") if current else None)
            or None,
            "likes": current["likes"] if current else None,
            "observed_at": current.get("observed_at") if current else None,
            "previous_recorded_day": prior_day,
            "previous_likes": prior["likes"] if prior else None,
            "last_fetched_likes": entry.get("previous_likes")
            if entry.get("previous_likes") is not None
            else (prior["likes"] if prior else None),
            "increase_since_previous_record": increase,
            "comparison_days": interval,
            "daily_increase": increase if current and interval == 1 else None,
            "status": status,
        }
    return {
        "date": report_date.isoformat(),
        "timezone": "Asia/Kolkata",
        "generated_at": datetime.now(like_history.IST).isoformat(),
        "uids": rows,
    }


def render_markdown(report: dict) -> str:
    header = (
        "| UID | Player Name | Likes on report date | "
        "Previous date | Previous likes | Change | Result |"
    )
    lines = [
        f"# Likes report — {report['date']} (IST)",
        "",
        "Each row compares one UID with its own previous recorded value.",
        "",
        header,
        "| --- | --- | ---: | --- | ---: | --- | --- |",
    ]
    for uid, row in report["uids"].items():
        player = row.get("player_name") or "—"
        likes = f"{row['likes']:,}" if row["likes"] is not None else "—"
        previous_likes = f"{row['previous_likes']:,}" if row["previous_likes"] is not None else "—"
        previous_day = row["previous_recorded_day"] or "—"
        delta = row["increase_since_previous_record"]
        change = f"{delta:+,}" if delta is not None else "—"
        if row["status"] == "gap":
            change += f" over {row['comparison_days']} days"
            result = "Gap in observations"
        elif row["status"] == "missing_today":
            result = "No observation on report date"
        elif row["status"] == "baseline":
            result = "First recorded day"
        else:
            result = "Change from previous day"
        lines.append(
            f"| {uid} | {player} | {likes} | "
            f"{previous_day} | {previous_likes} | {change} | {result} |"
        )
    if not report["uids"]:
        lines.extend(["", "No UIDs are present in the saved history."])
    lines.extend(
        [
            "",
            "Changes are measured between saved observations. Missing dates are shown explicitly; "
            "a change across several days is not a single-day increase.",
            "",
        ]
    )
    return "\n".join(lines)


def generate_report(settings: dict, day: str | None = None) -> dict:
    """Write JSON/Markdown without opening Telegram sessions or changing history."""
    if not like_history.HISTORY_PATH.is_file():
        raise FileNotFoundError(f"Likes history not found: {like_history.HISTORY_PATH}")
    selected_day = day or like_history.get_operational_date()
    target_uids = settings.get("uids")
    report = build_report(like_history.load_history(), selected_day, target_uids=target_uids)
    output_dir = Path(settings.get("output_dir", "data/reports"))
    if not output_dir.is_absolute():
        output_dir = like_history.ROOT / output_dir
    output_dir.mkdir(parents=True, exist_ok=True)
    report_name = settings.get("report_name", "like_report")
    json_path = output_dir / f"{report_name}_{report['date']}.json"
    markdown_path = output_dir / f"{report_name}_{report['date']}.md"
    markdown = render_markdown(report)
    json_path.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    markdown_path.write_text(markdown, encoding="utf-8")
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with Path(os.environ["GITHUB_STEP_SUMMARY"]).open("a", encoding="utf-8") as summary:
            summary.write(markdown + "\n")
    from src.utils.terminal_ui import log_like_report_table

    log_like_report_table(report, json_path=json_path, markdown_path=markdown_path)
    return report


BORDER = "──────────────────────────────"


def render_telegram_card(report: dict, uid: str, row: dict) -> str:
    """Render a mobile-friendly card-view message for a single UID."""
    day = report.get("date", "")
    time_str = ""
    gen_raw = report.get("generated_at")
    if gen_raw:
        try:
            dt = datetime.fromisoformat(gen_raw).astimezone(like_history.IST)
            time_str = dt.strftime("%I:%M %p")
        except Exception:
            pass
    if not time_str:
        time_str = datetime.now(like_history.IST).strftime("%I:%M %p")

    header_parts = ["LIKE INFORMATION REPORT"]
    if day:
        header_parts.append(day)
    if time_str:
        header_parts.append(time_str)

    name = row.get("player_name") or "—"
    safe_name = html.escape(name)
    likes = row.get("likes")
    likes_str = f"{likes:,}" if likes is not None else "—"
    prev_likes = (
        row.get("last_fetched_likes")
        if row.get("last_fetched_likes") is not None
        else row.get("previous_likes")
    )
    prev_likes_str = f"{prev_likes:,}" if prev_likes is not None else "—"

    delta = row.get("daily_increase")
    if delta is None:
        delta = row.get("increase_since_previous_record")
    delta_str = (f"+{delta:,}" if delta > 0 else f"{delta:,}") if delta is not None else "—"

    username = (row.get("telegram_username") or "").lstrip("@").strip()
    tg_name = (row.get("telegram_name") or "").strip()

    if tg_name and username and username != "—":
        safe_tg_name = html.escape(tg_name)
        tag_label = f'<a href="https://t.me/{username}">{safe_tg_name}</a>'
    elif tg_name:
        tag_label = html.escape(tg_name)
    elif username and username != "—":
        safe_user = html.escape(username)
        tag_label = f'<a href="https://t.me/{username}">@{safe_user}</a>'
    else:
        tag_label = "—"

    lines = [
        " • ".join(header_parts),
        BORDER,
        "┌ Like Info",
        f"├─ UID: {uid}",
        f"├─ Nickname: {safe_name}",
        f"├─ Last Fetched Likes: {prev_likes_str}",
        f"├─ Latest Fetched Likes: {likes_str}",
        f"├─ Added Likes Today: {delta_str}",
        f"├─ Current Total Likes: {likes_str}",
        f"└─ User: {tag_label}",
        BORDER,
    ]

    return "\n".join(lines).strip()


def render_telegram_messages(report: dict) -> list[str]:
    """Render mobile-friendly card-view Telegram messages, one per UID."""
    uids = report.get("uids", {})
    if not uids:
        day = report.get("date", "")
        return [f"LIKE INFORMATION REPORT • {day}\n⚠️ No UIDs tracked in history."]
    return [render_telegram_card(report, uid, row) for uid, row in uids.items()]


def render_telegram_message(report: dict) -> str:
    """Combine individual cards into a single string (for testing / backward compatibility)."""
    return "\n\n".join(render_telegram_messages(report))


async def send_report_telegram(report: dict, settings: dict, force: bool = False) -> list[int]:
    """Send formatted like report cards into configured Telegram groups, one message per user."""
    from src.config import API_HASH, API_ID, load_telethon_session, resolve_session_path
    from telethon import TelegramClient

    if not API_ID or not API_HASH:
        raise RuntimeError("Telegram API credentials missing")

    if os.environ.get("GITHUB_ACTIONS") != "true" and not force:
        from src.utils.schedule_guard import check_cron_window, check_public_workflows

        check_cron_window()
        check_public_workflows()

    groups = settings.get("groups", [])
    target_group_ids = [
        group["id"] if isinstance(group, dict) else group
        for group in groups
        if not isinstance(group, dict) or group.get("active", True)
    ]
    if not target_group_ids:
        target_group_ids = [-1003451378152]

    raw_sender = settings.get("sender_account", "nitish1")
    session_path = resolve_session_path(raw_sender, prefer_yogesh_anytime=True)
    session_source = load_telethon_session(session_path)

    messages = render_telegram_messages(report)
    sent_ids = []

    async with TelegramClient(session_source, API_ID, API_HASH) as client:
        if not await client.is_user_authorized():
            raise RuntimeError(f"Session {session_path.name} is no longer authorized")
        for gid in target_group_ids:
            for text in messages:
                sent = await client.send_message(
                    int(gid),
                    text,
                    parse_mode="html",
                    link_preview=False,
                )
                print(
                    f"📬 [Like Report] Dispatched report card to group {gid} "
                    f"(Message ID: {sent.id})"
                )
                sent_ids.append(sent.id)
                if len(messages) > 1:
                    await asyncio.sleep(1.0)

        # Optional: one last /level query AFTER the report cards, so the bot reply
        # sits directly under the final card and both fit on one screen.
        final_uid = str(settings.get("final_level_uid") or "").strip()
        if final_uid:
            if not re.fullmatch(r"\d+", final_uid):
                raise ValueError("final_level_uid must contain digits only")
            target = int(target_group_ids[0])
            sent = await client.send_message(target, f"/level {final_uid}")
            print(
                f"📨 [Like Report] Final /level {final_uid} sent to group {target} "
                f"(Message ID: {sent.id})"
            )
            sent_ids.append(sent.id)

    return sent_ids
