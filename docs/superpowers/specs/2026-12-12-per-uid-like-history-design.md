# Per-UID permanent likes history + small hot report file

Date: 2026-12-12
Status: awaiting approval

## Intent

Keep every UID's daily likes history permanently, while the file the report
loads stays small and never grows.

## Goals

- No daily sample is ever deleted; every UID keeps its full series forever.
- `data/like_history.json` stays at roughly 22 KB forever (last 7 operational
  days plus one older baseline sample per UID).
- The report loads only the hot file, so its cost stays constant.
- Report output remains byte-identical to the current output for the same day.
- The user's configured UID order and the absence of `final_level_uid` stay
  unchanged.

## Non-goals

- No change to report rendering, UID ordering, or Telegram sending.
- No change to how `record_likes()` captures a sample.
- No new database or binary format.

## Storage layout

```
data/like_history.json                          hot file, report reads only this
data/archive/like_history/1852353345.jsonl      permanent per-UID history
data/archive/like_history/2512117368.jsonl
...
```

Hot file keeps the existing schema, compact single line:

```json
{"timezone":"Asia/Kolkata","uids":{"1852353345":{
  "player_name":"Ƙᴀɪᴅɪ⁷⁸⁶","telegram_username":"@nitish1201",
  "telegram_name":"Nitish Kartik","previous_likes":129555,
  "change_from_previous_observation":79,
  "latest":{"likes":129634,"observed_at":"2026-12-12T16:42:01+05:30"},
  "daily":{"2026-12-06":{"likes":129200,"observed_at":"..."},
           "2026-12-12":{"likes":129634,"observed_at":"..."}}}}}
```

Archive file is append-only, one line per operational day:

```json
{"day":"2026-11-09","likes":126181,"observed_at":"2026-11-09T17:19:00.787386+05:30"}
{"day":"2026-11-10","likes":126327,"observed_at":"2026-11-11T03:15:58+05:30"}
```

## Behaviour

- `HOT_HISTORY_DAYS = 7`. The hot file keeps every sample from the last 7
  operational days, plus the newest sample older than that per UID as the
  baseline. The baseline is what lets a UID that disappears for weeks still
  report a real `gap` instead of "first recorded day".
- On `save_history()`, samples older than the window are appended to the UID's
  archive (skipped if the archive's last line already has that day), then
  removed from the hot copy. The in-memory decorated view is unchanged.
- `load_history()`, `build_report()`, `daily_uid_summary()`, `validate_history()`
  and `merge_history()` keep working on the hot file without changes.
- Archives are never read on the report path. They can be read by an audit
  script or `grep`.
- Workflow: the commit step also stages `data/archive`, and the artifact step
  uploads both the hot file and the archives. Artifact restore keeps working
  because it only merges the hot file.

## Why this shape

- **Option 1 (prune and drop)** would lose history; rejected.
- **Option 3 (live per-UID files + index)** is the cleanest git layout, but it
  rewrites load/save/merge/restore and `daily`-based consumers. Deferred until
  the hot file actually becomes a problem.
- **Option 2B (this design)** keeps every sample forever, keeps the report
  input at ~21 KB, and touches only the save path plus the workflow.

## Migration

- Keep `2026-12-06` .. `2026-12-12` plus one baseline per UID in the hot file
  (209 samples, ~21.3 KB).
- Move the other 626 samples into per-UID archives; total stays 835.
- Verify the sum of hot + archived samples equals 835 and the report for
  2026-12-12 is unchanged.

## Tests

- Saving prunes samples older than the window and appends them exactly once.
- The baseline sample older than the window is retained.
- Loading the hot file and generating the report gives the same rows.
- `validate_history()` passes; save/load/save is idempotent.
- No archive line is duplicated when the same day is saved twice.
