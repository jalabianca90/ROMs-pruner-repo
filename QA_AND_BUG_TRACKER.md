# QA and Bug Tracker

This document tracks feature verification and reported issues for the ROMs
Curation & Pruning Suite. It distinguishes automated test coverage from manual
checks against a real ROM library.

## Status and reporting rules

- **Verified (automated)** means the listed behavior is covered by automated
  tests and those tests passed at the recorded date and time. It does not imply
  that every option or real-library scenario was tested.
- **Verified (manual)** means a person ran the feature and recorded the setup
  and result.
- **Untested** means there is no recorded verification.
- **Partial** means only the specific behavior described has been verified.
- Bug statuses are **Unresolved** or **Resolved**. Mark a bug resolved only
  after the fix is verified; record the verification method and date/time.
- Record timestamps in ISO 8601 with the local UTC offset. For every check,
  identify who performed it and whether it was manual or automated. Automated
  runs initiated by an agent should say **Automated (agent)**; checks performed
  by the project owner should say **Manual (user)**.
- A passing test run is evidence only for the behavior those tests exercise.
  Do not treat it as a manual check of the GUI, CLI output, or a full library.

## Feature verification

| Area | Verification status | Evidence / scope | Last checked | Method / performer |
|---|---|---|---|---|
| ROM filename parsing, header extraction, ZIP inspection, hashing, duplicate detection, 1G1R selection, gamelist audit, pipeline | Partial | Core unit tests cover representative cases, including a pipeline run; this is not full CLI or real-library validation. | 2026-12-03 20:05 -05:00 | Automated (agent); full test suite passed |
| Inventory creation, manifest comparison/update, manifest discovery, gamelist cross-check and duplicate-title analysis | Partial | Dedicated tests cover these behaviors, including corrupt XML handling and comparison/update safeguards. | 2026-12-03 20:05 -05:00 | Automated (agent); full test suite passed |
| CLI help and `stats` output | Untested | No recorded CLI invocation or dedicated tests. | — | — |
| CLI `curate` reporting and action execution | Partial | Core pipeline is covered, but CLI output and the surfaced action result/errors are not covered by the test suite. See BUG-001. | — | — |
| CLI transfer planning and execution | Untested | No recorded CLI invocation or dedicated tests. | — | — |
| Official database verification against installed DAT/RDB data | Untested | No recorded test against a real database collection and ROM library. | — | — |
| Web GUI workflow and manual review/execution | Untested | No recorded end-to-end GUI validation. | — | — |

### Latest automated test run

- **Timestamp:** 2026-12-03 20:05 -05:00
- **Command:** `python -m unittest discover tests`
- **Result:** 31 tests passed
- **Performed by:** Automated (agent)
- **Scope note:** This records the current repository test suite only. It does
  not certify untested CLI commands, GUI workflows, real DAT/RDB lookups, or
  real-library behavior.

## Bug reports

### BUG-001 — CLI curation can report success-shaped output after action errors

- **Reported:** 2026-12-03T20:05:23-05:00
- **Reported by:** Agent (code inspection); not yet reproduced by the project owner
- **Status:** Unresolved
- **Verification:** Code inspection only; runtime reproduction and regression
  test are still needed.
- **Area:** `rom_cli.py` curation execution reporting
- **Description:** `ActionEngine.execute_plan` returns a status and an errors
  list, but the CLI prints “Execution complete” and the processed count without
  checking or displaying either. A failed action can therefore be presented as
  successful completion.
- **Next step:** Reproduce an action failure through `curate`, then update the
  CLI to show the returned status and errors and add a focused regression test.
- **Resolution record:** Not resolved.

## New check / bug template

Copy this entry when recording a feature check:

```text
Feature:
Status: Verified (automated) / Verified (manual) / Partial / Untested
Date/time (ISO 8601 with offset):
Performed by: Automated (agent) / Manual (user) / other
Command or setup:
Result and scope:
Evidence (test name, log, or notes):
```

Copy this entry when reporting an issue:

```text
ID:
Title:
Reported date/time (ISO 8601 with offset):
Reported by:
Status: Unresolved
Area:
Steps to reproduce:
Expected:
Actual:
Verification method / performer:
Resolution and verification date/time:
```
