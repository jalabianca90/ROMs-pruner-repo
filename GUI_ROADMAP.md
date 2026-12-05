# GUI Feature Hub Roadmap

**Recorded:** 2026-12-03T20:23:40-05:00  
**Status:** Planned  
**Priority:** GUI work; CLI enhancements are deferred

## Goal

Make the local web GUI the primary user experience by adding a feature hub and
standalone pages for the existing CLI capabilities. Reuse the current visual
style and core implementation. Preserve the existing five-step curation wizard
and its behavior.

The planned feature areas are:

1. **Curation** — the current five-step wizard, opened from the hub.
2. **Library Stats** — scan a selected library and show system counts and total
   size.
3. **Inventory** — create and compare library manifests, discover manifests
   and frontend gamelists, and review reconciliation results.
4. **Transfer** — create a source-to-target transfer plan, review it, then
   explicitly confirm copying.

## Principles and scope

- Keep the existing dark styling and vanilla JavaScript/FastAPI architecture.
- Call shared Python/core functions through the web API; do not invoke CLI
  subprocesses from the GUI.
- Keep the curation wizard available from the hub without rewriting its
  pipeline or changing its existing flow.
- Show a review/preview before any operation writes or moves files. Stats and
  inventory discovery/comparison remain read-only. Creating or refreshing an
  inventory and executing a transfer require explicit confirmation.
- Show progress, clear errors, and final results for long-running operations.
  A failed or partial operation must not look like a successful one.
- Provide **safe backout / cooperative cancellation** ("Stop Scan" / cancel)
  for all long-running operations (scanning, comparison, inventory, and
  transfer execution) so users can wind down a process cleanly without killing
  the server or corrupting files.
- CLI UX and new CLI features are deferred; this plan exposes existing
  capabilities through the GUI.

## Delivery phases

### 1. Feature hub and navigation

- Make the hub the GUI's initial screen.
- Add feature cards with concise descriptions and actions to open each page.
- Provide consistent navigation back to the hub.
- Route the Curation card into the existing five-step wizard; keep its current
  controls, analysis, review, and execution flow intact.

**Acceptance:** The app opens to the hub; each card opens the intended feature;
the existing curation workflow remains usable end to end.

### 2. Library Stats page

- Accept a library root path using the existing path-entry style.
- Run the existing scanner/statistics logic and display total ROM count, total
  size, and per-system counts.
- Include loading, empty-library, and invalid-path/error states.
- Do not write or modify files.

**Acceptance:** Results are clear and match the core scan for the same path;
invalid paths are surfaced; the operation is read-only.

### 3. Inventory page

- Offer the existing inventory modes: create a manifest, compare against a
  baseline, and discover manifests/gamelists.
- Provide the relevant path/options for each mode, including optional extra
  discovery roots and verbose progress where useful.
- Present a preview before creating a manifest or refreshing a baseline.
- For comparisons, show added, missing, changed, and unchanged counts and
  useful details, including the gamelist cross-check summary.
- Require a separate confirmation before writing a new manifest or updating a
  baseline. Explain the backup and missing/returned history behavior.
- Keep discovery and comparison read-only; never import unknown manifest
  candidates automatically.

**Acceptance:** Each mode displays its intended results; comparison and
discovery do not write files; manifest creation/update happens only after
explicit confirmation and preserves the existing backup/history safeguards.

### 4. Transfer & Directory Comparison page

**Primary Use Case:** Consolidating ROM libraries across multiple devices (e.g., freeing space on a laptop hard drive by moving curated ROMs onto a large master SD card, and incorporating games from an Android handheld's internal storage and SD card) while trimming unwanted ROMs.

- **Two-Directory Comparison & Master Selection:**
  - Accept two ROM directory paths (across different storage devices) and scan/display their contents with stats and side-by-side comparisons.
  - Allow choosing a global **Master** directory, or selecting the Master folder on a **system-by-system** basis.
  - Support **Merge (Master Wins)** vs. **Mirror (Strict Sync)** semantics, plus optional system folder name mapping (e.g., `snes` ↔ `sfc`, `genesis` ↔ `megadrive`).
- **ROM Identity, Multi-File & Companion Handling:**
  - Support matching by exact filename, normalized title (ignoring region/revision/extension tags), or hash (e.g., CRC32 from archive headers).
  - Treat multi-file/multi-disc games (`.cue`+`.bin`, `.gdi`, `.m3u`+`.chd`) as single logical units.
  - Account for companion files (saves `.srm`/`.sav`, save states, BIOS, patches, scraped media).
- **Algorithmic Defaults & Manual Overrides:**
  - Allow choosing an algorithm to populate default decisions: removing predetermined unwanted ROMs altogether and selecting the preferred ROM file when differences exist.
  - Provide filterable comparison views (`Only in A`, `Only in B`, `Conflict`, `Identical`, `Flagged Unwanted`) and allow manual per-ROM overrides before execution.
- **Storage Safety & Execution:**
  - Build and display an **Execution Plan** preview (files to copy, replace, move/delete, net space change per device) without modifying files.
  - Run pre-flight checks: destination free space and filesystem limits (e.g., FAT32 4 GB file size limit).
  - Require explicit confirmation before executing; use atomic/verified transfers (verify size/hash before deleting source when moving/freeing space) and handle removable drive disconnects gracefully.
  - Support optional quarantine/backup for deleted/replaced ROMs instead of immediate permanent deletion.
  - Display copied, moved, skipped, deleted, and failed file outcomes without reporting partial failure as success.

**Acceptance:** Preview does not copy or delete files; insufficient space or FAT32 limit violations prevent execution; algorithmic defaults can be overridden; confirmed transfers show an accurate final result and errors.

### 5. Integration and regression checks

- Add focused tests for new API behavior, results, errors, and write-confirmation
  boundaries.
- Validate the existing curation flow after navigation changes.
- Manually exercise each page with a small test library and record the
  performer, method, and date/time in [QA_AND_BUG_TRACKER.md](./QA_AND_BUG_TRACKER.md).

## Implementation notes

The current GUI is a static single-page app with wizard-step navigation in
`web/static/index.html` and `web/static/app.js`. `web/server.py` currently
exposes systems/database discovery and curation pipeline endpoints, but not
dedicated stats, inventory, or transfer operations. Those API operations and
their progress/result handling are part of this work.

Inventory comparison and updates have several modes and safety guarantees, so
the Inventory page is expected to be the most involved feature. Transfer also
needs careful result reporting and a clear separation between preview and
execution.

### Core Reuse, Improvements & Fat-Trimming Plan

- **Reuse existing core:** `RomScanner` (`core/scanner.py`), `RomParser`
  (`core/rom_parser.py`), `OneGOneRPruner.calculate_score()`
  (`core/pruner_1g1r.py`), and `ActionEngine` (`core/actions.py`).
- **Two-directory comparison layer (`core/comparator.py`):** Decouple comparison
  from the single-root curation pipeline so two roots can be scanned,
  system-mapped (e.g., `snes` ↔ `sfc`), and diffed side-by-side.
- **Multi-file & companion awareness:** Group `.cue`+`.bin`, `.gdi`, and
  `.m3u`+`.chd` sets as single logical units, and track companion files (`.srm`,
  `.sav`, `gamelist.xml`, `images/`) during transfers.
- **Hardened `ActionEngine`:** Add FAT32 4 GB file-size pre-flight checks and
  post-copy size/hash verification before deleting source files when freeing
  space.
- **Clean API separation:** Add `/api/transfer/compare` (read-only) and
  `/api/transfer/execute` (explicit confirmation) in `web/server.py` without
  modifying the existing `/api/pipeline/*` wizard endpoints.
- **Incremental / Cached Directory Scans:** Cache per-file scan metadata
  (`relative_path`, `size_bytes`, `mtime_ns`, parsed tags, CRC/header info)
  keyed by directory root so repeat scans of frequently used ROM directories
  only re-inspect new or modified files.
- **Quarantine Policy (`_Quarantine`):** Keep optional Quarantine as a safe
  undo buffer instead of immediate permanent deletion, but exclude
  `_Quarantine` from all system/ROM scans (and prefer placing it outside the
  ROM root by default).

## Rough effort

For one developer reusing the current core and styling, estimate **about 5–8
developer-days** for the feature hub, three functional pages, API integration,
focused automated tests, and manual polish. Treat this as an initial estimate;
revise it after the hub and first API-backed page establish the implementation
pattern.

## Not included in this phase

- New CLI commands or CLI UX improvements.
- Replacing or redesigning the curation pipeline.
- Automatic library watching or background scheduling.
- Automatic import/merge of unknown manifest formats.
