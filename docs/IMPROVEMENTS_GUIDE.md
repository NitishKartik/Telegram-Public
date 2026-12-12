# Project improvements: what changed and what it means

This guide explains the recent development-tooling and documentation changes. It
is intended for the project owner, not just contributors familiar with Python.

## In one minute

The application still runs the same way: for example, `python main.py --time
info_bot`. The main changes add developer checks and shortcuts:

- `pyproject.toml` configures Ruff and pytest, and records development tools.
- Ruff formatting and safe lint fixes changed whitespace/imports and some
  equivalent syntax in application and test files.
- `config/schedule.json` is a human-readable transcription of the active
  cron-job.org schedules observed during the December 12, 2026 review.
- `Makefile` provides short commands for common development and application
  tasks.
- `.github/workflows/fleet-runner.yml` is a workflow file in the working tree.
  **Do not assume it is safe to run or a faithful copy of the remote workflow
  until it has been compared with the repository's GitHub version and its
  secrets, artifact handling, dispatch inputs, and concurrency behavior have
  been verified.**

The verified local checks after these changes were: **22 tests passed**,
**Ruff reported no lint errors for `src/` and `tests/`**, and
`python main.py --summary` ran successfully. MyPy was not run because it could
not be installed in this Android/Termux environment.

## What the files do

### `pyproject.toml`

Python projects commonly use this file for package/build metadata and tool
settings. Here it configures:

- **Ruff**: code linting and formatting. `ruff check src/ tests/` reports
  selected issues; `ruff format src/ tests/` formats Python files.
- **pytest**: discovers tests in `tests/`, supports pytest-asyncio, and sets
  the default test output.
- **MyPy**: intended type-checking settings; this does not add type hints or
  mean that type checking has passed.
- **Coverage**: defaults for a future coverage run; coverage was not measured.
- **Development dependencies** under the `dev` extra.

The `[project]` section also declares package metadata. This project is
currently used as a script/repository, not verified as a distributable Python
package. The metadata should be reviewed before publishing or relying on
`pip install -e .`.

### Python source and test files

Ruff formatting and safe lint autofixes altered files under `src/` and
`tests/`. The changes are primarily import ordering, line wrapping, modern
equivalent type syntax, and removal of unused imports. The test suite passed
after those edits, which is evidence that the covered behaviors remain intact.
It is not proof that every runtime path or Telegram interaction is unchanged.

No intentional product feature was added to the Telegram runner by the lint
pass. Review the diff before merging, as with any automated refactor.

### `config/schedule.json`

This is a **reference snapshot**, not an active scheduler and not yet a source
of truth used by the application. It records the enabled cron-job.org jobs
returned by the API during the review, in Asia/Kolkata time. To make it
authoritative would require code or a synchronization process that validates
and applies it; neither is implemented here.

The cron API response showed enabled jobs dispatching GitHub Actions workflow
dispatch URLs. Their schedule fields describe times and timezone, but the
response examined here did not establish which `--time` input each job sends.
Accordingly, `config_job` labels in this snapshot are inferred from titles
and current config names. Confirm each mapping from cron-job.org request
payloads or run history before relying on it.

Run `python -m src.utils.schedule_validation` (or `make validate-schedule`) to
check its basic structure, supported five-field cron syntax, duplicate IDs,
and that each `config_job` exists in `master_config.json`. This is a local
static check only; it does not verify cron-job.org, prove the inferred mappings
are correct, or check that two schedules overlap. Its cron parser deliberately
supports a practical subset (wildcards, numeric lists, ranges, and steps), not
every extension supported by every cron provider.

The validator also prints advisory warnings when enabled jobs share minute and
hour values. These are **possible** overlaps: it intentionally does not compare
day-of-month, month, or weekday fields, so the warning is conservative. Treat
it as a prompt to inspect the live jobs and shared Telegram sessions—not as
proof that two executions will coincide or conflict. Warnings do not fail
validation because concurrent schedules may be intentional.

When overlapping entries map to jobs that use the same active session name,
the warning names the shared session(s). This flags a potential simultaneous
login/session-use conflict, but is still only a static warning: it does not
know actual run duration, network delays, or whether the cron entries really
overlap on the same calendar date.

There were also enabled schedules with the same minute (for example, two jobs
at 04:15 IST). This snapshot preserves them; it does not determine whether
they conflict or whether that is intentional.

### `Makefile`

The Makefile groups repeatable commands:

| Command | Meaning |
|---|---|
| `make help` | Show available shortcuts |
| `make test` | Run pytest |
| `make lint` | Run Ruff checks |
| `make format` | Format and apply Ruff's safe fixes |
| `make typecheck` | Run MyPy, if installed |
| `make check` | Run lint, typecheck, then tests |
| `make summary` | Show the current daily summary |
| `make run-info` | Run the `info_bot` configuration job |
| `make show-uid UID=...` | Show saved history for a UID |

Some Makefile targets invoke live Telegram operations. `make check` also
depends on MyPy being installed. Review the command before running a target
that contacts Telegram or sends messages.

### `.github/workflows/fleet-runner.yml` — caution

This path existed in the working tree and was edited during the previous work.
The earlier explanation that it was simply “missing locally” was not a safe
assumption: the path appears as a modified tracked file in the current Git
status. Therefore it may contain prior project work, and the current file
must not be treated as a newly authored, verified workflow.

The previous workflow edit included a `schedule` section with commented-out
cron lines, downloads of artifacts that may not exist on a first run, and
credentials/session setup from GitHub secrets. These details require careful
review against the existing remote workflow and GitHub configuration. A
workflow dispatch sent by cron-job.org also needs a valid GitHub token and
the expected dispatch input; do not infer those from the URL alone.

Before using or pushing the workflow:

1. Compare the current file with the known-good version in Git/GitHub.
2. Confirm the workflow is enabled only in the intended repository.
3. Confirm all secret names and session formats match the existing setup.
4. Verify first-run behavior when no artifacts exist.
5. Verify how the cron request supplies the `time` input.
6. Add concurrency protection if overlapping jobs could use the same
   Telegram session.
7. Validate with a non-sending/test job before enabling live runs.

Do not use `git checkout`, reset, or overwrite the file blindly; preserve and
inspect any pre-existing work.

## How to run the checks

Install the project dependencies using the existing `requirements.txt`, plus
the development tools available for your platform. On a platform where the
Ruff binary can be installed:

```sh
ruff check src/ tests/
ruff format --check src/ tests/
python -m pytest tests/ -v --tb=short
```

The previous Android session installed pytest and Ruff using platform package
tools. Installing the full `.[dev]` extra failed because native tool wheels
were unavailable for this Android environment. MyPy installation also failed.
That is an environment limitation, not a passing MyPy result.

## What this does not improve yet

- No change makes Telegram automation “anti-ban safe”; rate limits and
  platform rules still apply.
- The cron snapshot does not automatically update cron-job.org.
- The workflow has not been proven equivalent to the live remote workflow.
- There is no verified MyPy result, coverage percentage, or production CI run.
- No broad architectural restructure was performed.
- Passing unit tests does not test real Telegram logins, sends, cron dispatch,
  GitHub secrets, or workflow artifact behavior.

## Suggested next steps

1. Review `git diff`, especially the workflow and application source edits.
2. Verify the live workflow and cron input mappings before relying on them.
3. Run checks on the intended Linux/GitHub Actions environment.
4. Only then consider adding CI enforcement or making the schedule data
   executable/authoritative.

## Master configuration preflight

Run `python -m src.utils.config_validation` or `make validate-config` to
validate the current `config/master_config.json` without logging in to Telegram.
The checker validates job envelopes, accounts, message fields, groups, report
UIDs/sender, repeat counts, and configured timing ranges. It returns exit code
0 for valid config, 1 for validation errors, and 2 when it cannot read/parse
the file.

This first version intentionally does not verify session file existence,
whether a Telegram destination is reachable, or whether a report sender is
authorized. It also does not modify `main.py` to block job execution; use it
manually until its behavior and current-config results have been reviewed.

## Record of this iteration

| Change | Benefit | Verification / limitation |
|---|---|---|
| Ruff/pytest settings in `pyproject.toml` | Consistent local lint, format, and test commands | Ruff clean; 22 tests pass |
| Ruff edits to Python files | Consistent formatting and several lint fixes | Unit tests pass; still review diff |
| Schedule snapshot | Makes observed schedules easier to read and discuss | Snapshot only; job input mapping partly inferred |
| Makefile | Shortcuts for repeatable commands | Targets have not all been exercised |
| Workflow file edit | Makes workflow configuration visible in the working tree | Not verified; inspect before use |
