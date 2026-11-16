# Changelog

All notable changes to the **ROMs Curation & Pruning Suite** will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

---

## [Unreleased]

### Added
- **Initial ROM Library Inventory** (`core/library_manifest.py`, `rom_cli.py`):
  - Added an `inventory` command that scans a library using the existing ROM scanner and writes a versioned JSON manifest with relative paths and available ROM/archive metadata.
  - Added read-only dry-run comparison against a prior library manifest, reporting added, missing, changed, and unchanged ROMs.
  - Added a live ROM-indexing spinner and optional `--verbose` scan progress logs.
  - Added an explicitly confirmed `--update` flow that backs up and atomically refreshes a baseline while logging missing and returned ROM observations with UTC timestamps.
  - Added read-only discovery of compatible app manifests and likely unknown manifest candidates under the library and optional search roots. Unknown formats are not imported automatically.
  - Added RetroBat / EmulationStation gamelist discovery and read-only cross-checks against scanned ROM files during manifest comparison.
  - Summarized gamelist discrepancies by file path and counts rather than printing individual game entries.
  - Added read-only ancillary gamelist analysis for duplicate ROM paths and possible duplicate entries, matching normalized game names and release-tag-stripped filename titles.
  - Automatic library watching is not included yet.

## [2.1.0] - 2026-11-08

### Added
- **Official Database Verification Engine** (`core/dat_engine.py`):
  - Integrates 140+ official Libretro RDB databases (auto-detected from RetroBat / RetroArch).
  - Fast CRC32, MD5, and Serial lookup matching ROMs against official No-Intro checksums.
  - Detects mislabeled games and flags them with official clean names.
- **Cartridge Internal Header Inspection** (`core/header_inspector.py`):
  - Reads Nintendo GBA GameCode/Serial (offset `0xAC`) and NDS headers directly from ROM binaries.
  - Automatically clusters cross-regional releases sharing the same base ID even when localized titles completely differ (e.g., *Avatar: The Last Airbender* vs. *Avatar: The Legend of Aang*).
- **Archive Inner-ROM Inspection** (`core/scanner.py`):
  - Peeks inside `.zip` files to extract the inner ROM filename and CRC32 without extracting to disk.
  - Fixes region/revision tag loss caused by simplified outer archive filenames.
- **Gamelist Scraped Title Matching** (`core/deduper.py`, `core/pruner_1g1r.py`):
  - Cross-references RetroBat's `gamelist.xml` to match games scraped under the same title.
- **GUI Review Enhancements** (`web/static/`):
  - Added new KPI cards: *Verified (No-Intro)* and *Mislabeled ROMs*.
  - Added *Mislabeled & Verified* review tab showing current disk name alongside the official verified name.
  - Added toggles for database verification, inner archive inspection, and serial matching.
- **Expanded Test Suite** (`tests/test_core.py`):
  - Added unit tests for GBA header extraction, serial clustering, and inner ZIP metadata inspection (12/12 passing).

---

## [2.0.0] - 2026-11-08

### Added
- **Interactive Local Web GUI** (`web/`):
  - Built with FastAPI backend and responsive single-page desktop interface (zero external build tools required).
  - 5-stage curation wizard: Library Setup, Module Configuration, Live Analysis, Interactive Review, and Execution.
  - Real-time progress tracking, stage badges, and streaming terminal logs.
  - Interactive Review Screen with one-click *"Keep This Instead"* overrides and tabs for Duplicates, 1G1R, and Gamelist issues.
  - One-click launcher script `run_gui.py` that boots the server and automatically opens the browser.
- **Modular Core Curation Engine** (`core/`):
  - `rom_parser.py`: Standard No-Intro / Redump / TOSEC filename parser.
  - `hasher.py`: Sample MD5, full MD5, and SHA-256 hashing.
  - `scanner.py`: Folder-hierarchy system detection, depth limiting, and noise filtering.
  - `deduper.py`: Duplicate grouping by content hash or canonical title.
  - `pruner_1g1r.py`: 1G1R scoring with region priority, revision bonuses, and tag penalties.
  - `gamelist.py`: RetroBat / EmulationStation `gamelist.xml` dead entry and orphaned media auditing.
  - `actions.py`: Safe action execution with non-destructive quarantine, target transfer, and disk space pre-checks.
  - `pipeline.py`: Multi-stage pipeline orchestrator.
- **Enhanced CLI** (`rom_cli.py`):
  - Subcommands: `gui`, `stats`, `curate`, `manifest`, and `transfer`.

### Changed
- Transplanted and reorganized utilities from nanobot workspace.
- Refactored deduplication logic from basic interactive script into modular pipeline architecture.

### Deprecated / Archived
- Legacy text-menu script (`ROMs-Pruner.py`) archived into `Archive/`.

---

## [1.0.0] - 2025-05-23

### Added
- Initial text-based interactive menu CLI (`ROMs-Pruner.py`).
- Basic SHA-256 duplicate scanning with manual delete prompts.
- Basic ROM organization into system directories by file extension.
