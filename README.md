# ROMs Curation & Pruning Suite

A fast, comprehensive ROM library curation suite featuring an interactive local Web GUI, official database verification (No-Intro & Libretro RDB), 1G1R (1 Game, 1 ROM) regional pruning, and RetroBat / EmulationStation frontend synchronization.

---

## Key Features

- **Interactive 5-Stage Web GUI**:
  - Step 1: **Library & Scope** — Auto-detects systems and ROM counts across your directories.
  - Step 2: **Configurable Modules** — Toggle and fine-tune Deduplication, 1G1R, Database Auditing, and Gamelist Sync.
  - Step 3: **Real-Time Analysis** — Live progress bar, stage indicators, and streaming terminal logs.
  - Step 4: **Interactive Review & Overrides** — Review duplicate sets, 1G1R decisions, and mislabeled games with one-click *"Keep This Instead"* overrides.
  - Step 5: **Safe Execution** — Non-destructive quarantine, target transfer, or in-place deletion with execution reports.
- **Official Database Verification (No-Intro & Libretro RDB)**:
  - Connects to 140+ official databases (auto-detected from RetroBat / RetroArch or custom DAT directories).
  - Matches ROMs against official CRC32, MD5, and Serial codes in milliseconds.
  - Flags mislabeled files and displays their official clean names.
- **True 1G1R (1 Game, 1 ROM) Regional Pruning**:
  - Customizable region priority ordering (e.g. `USA > World > Europe > Japan`).
  - Prioritizes higher revisions (e.g., `Rev 2` > `Rev 1` > unrevised).
  - Filters out betas, prototypes, demos, and bad dumps while preserving multi-disc releases (`Disc 1`, `Disc 2`).
- **Cartridge Internal Header & Cross-Regional Clustering**:
  - Inspects internal cartridge headers (GBA GameCode / Serial, NDS).
  - Groups regional releases that share the same base GameCode even when their localized titles are completely different (e.g., *Avatar: The Last Airbender* in North America vs. *Avatar: The Legend of Aang* in Europe).
- **Archive Inner-ROM Inspection**:
  - Peeks inside `.zip` files in milliseconds without unzipping to disk.
  - Extracts the actual ROM filename and CRC32, preserving region/revision tags even if the outer archive name is simplified.
- **RetroBat & EmulationStation Gamelist Sync**:
  - Audits `gamelist.xml` / `gameslist.xml` for dead entries pointing to deleted ROMs.
  - Identifies unindexed ROMs and orphaned media (images/videos without matching games).
  - Safely creates `.bak` backups before modifying gamelists.
- **Safety First**:
  - **Quarantine Mode (Default)**: Moves pruned or duplicate files to an `_Quarantine/` folder while mirroring system subfolder hierarchies for easy restoration.
  - **Drive Free Space Verification**: Pre-checks target drives before executing copy/transfer operations.

---

## Architecture Overview

```mermaid
flowchart TD
    subgraph UI ["User Interface Layer"]
        WebGUI["Web GUI (FastAPI + Embedded SPA)<br/>5-Stage Wizard & Interactive Reviewer"]
        CLI["CLI (rom_cli.py)<br/>Direct Scripting & Batch Execution"]
    end

    subgraph Core ["Core Curation Engine"]
        Orchestrator["Pipeline Orchestrator (core/pipeline.py)"]
        Scanner["Scanner & Archive Inspector (core/scanner.py)"]
        Header["Cartridge Header Inspector (core/header_inspector.py)"]
        DatEng["Official Database Engine (core/dat_engine.py)"]
        Parser["ROM Title & Tag Parser (core/rom_parser.py)"]
        Hasher["Hasher (core/hasher.py)"]
        Deduper["Duplicate Detector (core/deduper.py)"]
        Pruner["1G1R Regional Pruner (core/pruner_1g1r.py)"]
        Gamelist["Gamelist Auditor (core/gamelist.py)"]
        Actions["Action Engine (core/actions.py)"]
    end

    WebGUI --> Orchestrator
    CLI --> Orchestrator
    Orchestrator --> Scanner
    Orchestrator --> Header
    Orchestrator --> DatEng
    Orchestrator --> Parser
    Orchestrator --> Hasher
    Orchestrator --> Deduper
    Orchestrator --> Pruner
    Orchestrator --> Gamelist
    Orchestrator --> Actions
```

---

## Installation & Requirements

### Prerequisites
- Python 3.10+
- Dependencies:
  ```powershell
  pip install fastapi uvicorn rich msgpack
  ```

---

## Usage

### 1. Launching the Interactive Web GUI

Run the GUI launcher:
```powershell
python run_gui.py
```
*(Or via CLI: `python rom_cli.py gui`)*

This starts the local FastAPI server and automatically opens `http://127.0.0.1:8000` in your default browser.

### 2. Using the Command Line (CLI)

The CLI provides commands for scripting, stats, and headless curation:

#### Library Statistics
```powershell
python rom_cli.py stats "C:\RetroBat\roms"
```

#### Headless Curation Pipeline
Run a dry-run analysis with 1G1R pruning:
```powershell
python rom_cli.py curate "C:\RetroBat\roms" --oneg --dry-run
```

Run curation in quarantine mode (moves duplicates to `_Quarantine`):
```powershell
python rom_cli.py curate "C:\RetroBat\roms" --oneg --action quarantine
```

#### Transfer Manifest & Execution
Generate a dry-run transfer plan:
```powershell
python rom_cli.py manifest "C:\RetroBat\roms" "E:\roms" --filter .gba,.sfc
```

Execute a safe copy with disk space verification:
```powershell
python rom_cli.py transfer "C:\RetroBat\roms" "E:\roms" --filter .gba
```

#### ROM Library Inventory
Scan a ROM library and write a plain-text JSON inventory:
```powershell
python rom_cli.py inventory "C:\RetroBat\roms"
```

By default, this writes `rom-library-manifest.json` inside the library. Choose another output path with `--output`:
```powershell
python rom_cli.py inventory "C:\RetroBat\roms" --output "C:\Manifests\retrobat.json"
```

Compare a fresh scan with a previously generated manifest without writing or changing any files:
```powershell
python rom_cli.py inventory "C:\RetroBat\roms" --compare "C:\Manifests\retrobat.json"
```

Discover compatible app manifests under the library, and likely manifest files of unknown formats:
```powershell
python rom_cli.py inventory "C:\RetroBat\roms" --discover
```

Add one or more additional directories to search for sequestered manifests:
```powershell
python rom_cli.py inventory "C:\RetroBat\roms" --discover --search-root "D:\Backups" --search-root "C:\Manifests"
```

Discovery is read-only. App manifests are recognized by their format marker, regardless of their JSON filename. Likely unknown candidates are listed based on manifest-like filenames, but are never imported or merged automatically.

Discovery also identifies RetroBat / EmulationStation `gamelist.xml` and `gameslist.xml` files separately. During `--compare`, their game paths are cross-checked against the scanned ROM files. A compact per-file report shows each gamelist path, whether it is clean or has discrepancies, and counts of missing entries, unindexed entries, unlisted ROMs, invalid paths, duplicate paths, possible duplicate entries, and XML errors. Individual game entries are not printed in the terminal report. Gamelist metadata is supplemental only: it is not merged into or used to update the master manifest.

Duplicate analysis flags repeated references to the same resolved ROM path and possible duplicate gamelist entries on different paths. It matches normalized `<name>` values (Unicode normalization, case-insensitive, and punctuation/spacing-insensitive) and filename-derived titles after ROM release tags are removed. The summary distinguishes the number of entries involved, groups, and extra entries beyond one per group. These are potential duplicates, not confirmed duplicates. Per-entry paths, names, and scraper source labels are available in the comparison report data for later review, but are not printed in the terminal summary.

To review the comparison and then explicitly approve refreshing the baseline, add `--update`. A confirmation prompt is shown after the report:
```powershell
python rom_cli.py inventory "C:\RetroBat\roms" --compare "C:\Manifests\retrobat.json" --update
```

An approved refresh creates/replaces `retrobat.json.bak` before atomically updating the manifest. Missing ROMs are recorded in `retrobat.missing-history.jsonl` with a UTC observation timestamp and their previous manifest record. Repeated scans do not duplicate an ongoing missing event; a later refresh records a `returned` event if the ROM reappears. Comparison without `--update` remains read-only. The backup is the prior baseline, including any ROMs then reported missing.

Inventory scans and comparisons show a live spinner with the number of ROMs indexed. Add `--verbose` to log each scanner progress update:
```powershell
python rom_cli.py inventory "C:\RetroBat\roms" --compare "C:\Manifests\retrobat.json" --verbose
```

The dry-run report groups paths as added, missing, changed, or unchanged. A change is detected from a file-size difference or a differing CRC when both manifests have one; same-size content changes cannot be detected if a CRC is unavailable. The comparison accepts this application's versioned library manifest format.

The versioned manifest reuses the scanner's ROM extension rules and metadata. Paths are relative to the library root; archives are recorded as files, with the scanner's ZIP inner-filename and CRC metadata when available. Inventory generation does not modify ROM files. This command is separate from `manifest`, which remains the source-to-target transfer planner.

---

## Directory Structure

```text
ROMs-Pruner_proj/
├── core/                       # Core curation engine
│   ├── models.py               # Data models (RomFile, ActionPlan, PipelineConfig, etc.)
│   ├── scanner.py              # Directory scanner & ZIP inner-file inspector
│   ├── header_inspector.py     # GBA / NDS cartridge header parser
│   ├── dat_engine.py           # Libretro RDB & Logiqx XML DAT lookup engine
│   ├── rom_parser.py           # Standardized title, region, revision, tag parser
│   ├── hasher.py               # Fast sample MD5, full MD5, and SHA-256 hasher
│   ├── deduper.py              # Duplicate detector (Hash, Title, Serial, Gamelist)
│   ├── pruner_1g1r.py          # 1G1R scoring and selection engine
│   ├── gamelist.py             # EmulationStation / RetroBat gamelist.xml auditor
│   ├── actions.py              # Quarantine, copy, and deletion executor
│   └── pipeline.py             # Multi-stage pipeline orchestrator
├── web/                        # Local Web GUI
│   ├── server.py               # FastAPI REST & WebSocket server
│   └── static/                 # Embedded responsive SPA (HTML, CSS, Vanilla JS)
│       ├── index.html
│       ├── style.css
│       └── app.js
├── tests/                      # Automated unit test suite
│   └── test_core.py
├── Archive/                    # Legacy original script archive
│   └── ROMs-Pruner.py
├── rom_cli.py                  # CLI curation entry point
├── rom_utils.py                # Base library utilities
├── run_gui.py                  # Web GUI launcher
├── CHANGELOG.md                # Project version history
└── README.md                   # This document
```

---

## Running Unit Tests

Run the test suite using Python's built-in `unittest` runner:
```powershell
python -m unittest discover tests
```
*(The suite covers filename parsing, cartridge header extraction, ZIP inner inspection, 1G1R scoring, hash collision detection, gamelist auditing and analysis, manifest reconciliation, and pipeline execution.)*

## QA and Bug Tracking

Feature verification status and timestamped unresolved/resolved issues are
tracked in [QA_AND_BUG_TRACKER.md](./QA_AND_BUG_TRACKER.md). Automated test
coverage is distinguished from manual checks against a real ROM library.

## GUI Roadmap

The planned GUI feature hub, page scope, safety requirements, and implementation
estimate are documented in [GUI_ROADMAP.md](./GUI_ROADMAP.md).
