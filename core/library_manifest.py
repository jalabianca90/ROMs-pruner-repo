import json
import os
import shutil
import tempfile
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Any, Callable, Dict, List, Optional

from core.scanner import RomScanner
from core.gamelist import GamelistManager
from core.gamelist_analysis import analyze_gamelists


MANIFEST_FORMAT = "roms-pruner-library-manifest"
MANIFEST_VERSION = 1
MANIFEST_NAME_HINTS = (
    "manifest",
    "inventory",
    "catalog",
    "catalogue",
    "romlist",
    "rom-list",
    "rom_list",
    "romset",
)
MANIFEST_CANDIDATE_EXTENSIONS = {".bak", ".csv", ".dat", ".json", ".jsonl", ".txt", ".xml"}


def discover_library_manifests(
    library_root: str,
    search_roots: Optional[List[str]] = None
) -> Dict[str, Any]:
    """Find compatible app manifests and likely unknown manifest files, read-only."""
    roots = [Path(library_root).resolve(strict=True)]
    for search_root in search_roots or []:
        resolved_root = Path(search_root).resolve(strict=True)
        if any(resolved_root.is_relative_to(root) for root in roots):
            continue
        roots = [root for root in roots if not root.is_relative_to(resolved_root)]
        roots.append(resolved_root)

    for root in roots:
        if not root.is_dir():
            raise NotADirectoryError(f"Manifest search root is not a directory: {root}")

    recognized: Dict[str, Dict[str, Any]] = {}
    candidates: Dict[str, Dict[str, Any]] = {}
    gamelists: Dict[str, Dict[str, Any]] = {}
    warnings = []

    def walk_error(error: OSError) -> None:
        warnings.append(f"Cannot search '{error.filename}': {error}")

    for root in roots:
        for current_root, dirs, filenames in os.walk(root, onerror=walk_error):
            dirs.sort(key=str.casefold)
            for filename in sorted(filenames, key=str.casefold):
                path = Path(current_root) / filename
                suffix = path.suffix.lower()
                name_lower = filename.casefold()
                has_name_hint = any(hint in name_lower for hint in MANIFEST_NAME_HINTS)
                if name_lower in {name.casefold() for name in GamelistManager.TARGET_FILENAMES}:
                    normalized_path = os.path.normcase(str(path.resolve()))
                    gamelists[normalized_path] = {
                        "path": str(path.resolve()),
                        "filename": filename,
                        "system": Path(current_root).name,
                    }
                is_history = name_lower.endswith(".missing-history.jsonl")
                if is_history:
                    continue

                is_json_backup = name_lower.endswith(".json.bak")
                if suffix == ".json" or is_json_backup or (suffix == ".bak" and has_name_hint):
                    try:
                        with path.open("r", encoding="utf-8-sig") as manifest_file:
                            content = json.load(manifest_file)
                    except OSError as exc:
                        warnings.append(f"Cannot read '{path}': {exc}")
                        content = None
                    except (UnicodeError, json.JSONDecodeError):
                        content = None

                    if isinstance(content, dict) and content.get("format") == MANIFEST_FORMAT:
                        version = content.get("version")
                        files = content.get("files")
                        normalized_path = os.path.normcase(str(path.resolve()))
                        compatible_version = (
                            isinstance(version, int)
                            and not isinstance(version, bool)
                            and version == MANIFEST_VERSION
                        )
                        recognized[normalized_path] = {
                            "path": str(path.resolve()),
                            "version": version,
                            "compatible": compatible_version and isinstance(files, list),
                            "generated_at": content.get("generated_at"),
                            "library": content.get("library"),
                            "file_count": len(files) if isinstance(files, list) else None,
                            "is_backup": suffix == ".bak",
                        }
                        continue

                if has_name_hint and suffix in MANIFEST_CANDIDATE_EXTENSIONS:
                    normalized_path = os.path.normcase(str(path.resolve()))
                    try:
                        size_bytes = path.stat().st_size
                    except OSError as exc:
                        warnings.append(f"Cannot inspect '{path}': {exc}")
                        continue
                    candidates[normalized_path] = {
                        "path": str(path.resolve()),
                        "size_bytes": size_bytes,
                        "reason": "Filename resembles a manifest or inventory; format not recognized",
                    }

    sort_key = lambda record: record["path"].casefold()
    return {
        "recognized": sorted(recognized.values(), key=sort_key),
        "candidates": sorted(candidates.values(), key=sort_key),
        "gamelists": sorted(gamelists.values(), key=sort_key),
        "warnings": warnings,
        "searched_roots": [str(root) for root in roots],
    }


def _analyze_gamelists(library_root: Path, inventory_records: List[Dict[str, Any]]) -> Dict[str, Any]:
    return analyze_gamelists(library_root, inventory_records)


def _scan_library(
    library_root: str,
    scanner: Optional[RomScanner] = None,
    progress_cb: Optional[Callable[[int, str], None]] = None
) -> Dict[str, Any]:
    """Create an in-memory inventory using the shared ROM scanner."""
    root = Path(library_root).resolve(strict=True)
    if not root.is_dir():
        raise NotADirectoryError(f"Library root is not a directory: {root}")

    rom_scanner = scanner or RomScanner()
    roms = rom_scanner.scan_directory(str(root), progress_cb=progress_cb)

    files = []
    for rom in roms:
        rom_path = Path(rom.path).resolve()
        record = rom.to_dict()
        record["path"] = rom_path.relative_to(root).as_posix()
        files.append(record)

    files.sort(key=lambda item: item["path"].casefold())
    return {
        "format": MANIFEST_FORMAT,
        "version": MANIFEST_VERSION,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "library": {"name": root.name},
        "files": files,
    }


def _validate_manifest(manifest: Any) -> Dict[str, Any]:
    if not isinstance(manifest, dict):
        raise ValueError("Manifest must contain a JSON object")
    if manifest.get("format") != MANIFEST_FORMAT:
        raise ValueError(f"Unsupported manifest format: {manifest.get('format')!r}")
    version = manifest.get("version")
    if not isinstance(version, int) or isinstance(version, bool) or version != MANIFEST_VERSION:
        raise ValueError(f"Unsupported manifest version: {manifest.get('version')!r}")
    files = manifest.get("files")
    if not isinstance(files, list):
        raise ValueError("Manifest 'files' must be a list")

    seen_paths = set()
    for index, record in enumerate(files):
        if not isinstance(record, dict):
            raise ValueError(f"Manifest file entry {index} must be an object")

        relative_path = record.get("path")
        if not isinstance(relative_path, str) or not relative_path:
            raise ValueError(f"Manifest file entry {index} must have a non-empty path")
        normalized_path = relative_path.replace("\\", "/")
        path = PurePosixPath(normalized_path)
        windows_path = PureWindowsPath(relative_path)
        if (
            path.is_absolute()
            or windows_path.is_absolute()
            or windows_path.drive
            or ".." in path.parts
            or path.as_posix() == "."
        ):
            raise ValueError(f"Manifest file entry {index} has an unsafe path")

        path_key = path.as_posix().casefold()
        if path_key in seen_paths:
            raise ValueError(f"Manifest contains duplicate path: {relative_path}")
        seen_paths.add(path_key)

        size_bytes = record.get("size_bytes")
        if not isinstance(size_bytes, int) or isinstance(size_bytes, bool) or size_bytes < 0:
            raise ValueError(f"Manifest file entry {index} has invalid size_bytes")
        crc = record.get("crc")
        if crc is not None and not isinstance(crc, str):
            raise ValueError(f"Manifest file entry {index} has invalid crc")

    return manifest


def _change_reasons(previous: Dict[str, Any], current: Dict[str, Any]) -> List[str]:
    reasons = []
    if previous["size_bytes"] != current["size_bytes"]:
        reasons.append("size changed")

    previous_crc = previous.get("crc")
    current_crc = current.get("crc")
    if previous_crc and current_crc and previous_crc.lower() != current_crc.lower():
        reasons.append("CRC changed")
    return reasons


def compare_library_manifest(
    library_root: str,
    manifest_path: str,
    scanner: Optional[RomScanner] = None,
    progress_cb: Optional[Callable[[int, str], None]] = None
) -> Dict[str, Any]:
    """Compare a fresh scan with a prior manifest without writing any files."""
    report, _ = reconcile_library_manifest(
        library_root,
        manifest_path,
        scanner=scanner,
        progress_cb=progress_cb
    )
    return report


def reconcile_library_manifest(
    library_root: str,
    manifest_path: str,
    scanner: Optional[RomScanner] = None,
    progress_cb: Optional[Callable[[int, str], None]] = None
) -> tuple[Dict[str, Any], Dict[str, Any]]:
    """Return a comparison report and the scanned inventory for optional refresh."""
    try:
        baseline_stat = Path(manifest_path).stat()
        with open(manifest_path, "r", encoding="utf-8") as manifest_file:
            previous_manifest = json.load(manifest_file)
    except json.JSONDecodeError as exc:
        raise ValueError(f"Invalid JSON manifest: {exc}") from exc
    except OSError as exc:
        raise OSError(f"Cannot read manifest '{manifest_path}': {exc}") from exc

    previous_manifest = _validate_manifest(previous_manifest)
    root = Path(library_root).resolve(strict=True)
    current_manifest = _scan_library(str(root), scanner, progress_cb)
    gamelist_report = _analyze_gamelists(root, current_manifest["files"])
    try:
        baseline_relative_path = Path(manifest_path).resolve().relative_to(root).as_posix()
    except ValueError:
        baseline_relative_path = None
    if baseline_relative_path:
        baseline_key = PurePosixPath(baseline_relative_path).as_posix().casefold()
        current_manifest["files"] = [
            record for record in current_manifest["files"]
            if PurePosixPath(record["path"]).as_posix().casefold() != baseline_key
        ]

    previous_files = {
        PurePosixPath(record["path"].replace("\\", "/")).as_posix().casefold(): record
        for record in previous_manifest["files"]
    }
    current_files = {
        PurePosixPath(record["path"].replace("\\", "/")).as_posix().casefold(): record
        for record in current_manifest["files"]
    }

    added = []
    missing = []
    changed = []
    unchanged = []

    for path_key, current in current_files.items():
        previous = previous_files.get(path_key)
        if previous is None:
            added.append(current)
            continue

        reasons = _change_reasons(previous, current)
        if reasons:
            changed.append({
                "path": current["path"],
                "reasons": reasons,
                "previous": previous,
                "current": current,
            })
        else:
            unchanged.append(current)

    for path_key, previous in previous_files.items():
        if path_key not in current_files:
            missing.append(previous)

    added.sort(key=lambda item: item["path"].casefold())
    missing.sort(key=lambda item: item["path"].casefold())
    changed.sort(key=lambda item: item["path"].casefold())
    unchanged.sort(key=lambda item: item["path"].casefold())

    report = {
        "format": MANIFEST_FORMAT,
        "version": MANIFEST_VERSION,
        "baseline_manifest": str(Path(manifest_path).resolve()),
        "baseline_generated_at": previous_manifest.get("generated_at"),
        "library_root": str(root),
        "baseline_signature": {
            "size": baseline_stat.st_size,
            "modified_ns": baseline_stat.st_mtime_ns,
        },
        "library": current_manifest["library"],
        "gamelists": gamelist_report,
        "counts": {
            "added": len(added),
            "missing": len(missing),
            "changed": len(changed),
            "unchanged": len(unchanged),
        },
        "added": added,
        "missing": missing,
        "changed": changed,
        "unchanged": unchanged,
    }
    return report, current_manifest


def _atomic_write_json(path: Path, value: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            newline="\n",
            dir=str(path.parent),
            prefix=f".{path.name}.",
            suffix=".tmp",
            delete=False
        ) as temp_file:
            temp_path = temp_file.name
            json.dump(value, temp_file, ensure_ascii=False, indent=2)
            temp_file.write("\n")

        os.replace(temp_path, path)
        temp_path = None
    finally:
        if temp_path and os.path.exists(temp_path):
            os.unlink(temp_path)


def _atomic_copy(source: Path, destination: Path) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    temp_path = None
    try:
        with tempfile.NamedTemporaryFile(
            dir=str(destination.parent),
            prefix=f".{destination.name}.",
            suffix=".tmp",
            delete=False
        ) as temp_file:
            temp_path = temp_file.name

        shutil.copy2(source, temp_path)
        os.replace(temp_path, destination)
        temp_path = None
    finally:
        if temp_path and os.path.exists(temp_path):
            os.unlink(temp_path)


def _atomic_write_jsonl(path: Path, events: List[Dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            newline="\n",
            dir=str(path.parent),
            prefix=f".{path.name}.",
            suffix=".tmp",
            delete=False
        ) as temp_file:
            temp_path = temp_file.name
            for event in events:
                temp_file.write(json.dumps(event, ensure_ascii=False) + "\n")

        os.replace(temp_path, path)
        temp_path = None
    finally:
        if temp_path and os.path.exists(temp_path):
            os.unlink(temp_path)


def _history_path(manifest_path: Path) -> Path:
    return manifest_path.with_name(f"{manifest_path.stem}.missing-history.jsonl")


def _load_missing_history(path: Path) -> List[Dict[str, Any]]:
    if not path.exists():
        return []

    events = []
    try:
        with path.open("r", encoding="utf-8") as history_file:
            for line_number, line in enumerate(history_file, start=1):
                if not line.strip():
                    continue
                try:
                    event = json.loads(line)
                except json.JSONDecodeError as exc:
                    raise ValueError(
                        f"Invalid missing-history JSON on line {line_number}: {exc}"
                    ) from exc
                if (
                    not isinstance(event, dict)
                    or event.get("event") not in {"missing", "returned"}
                    or not isinstance(event.get("path"), str)
                    or not isinstance(event.get("observed_at"), str)
                ):
                    raise ValueError(f"Invalid missing-history event on line {line_number}")
                events.append(event)
    except OSError as exc:
        raise OSError(f"Cannot read missing history '{path}': {exc}") from exc
    return events


def update_library_manifest(
    library_root: str,
    manifest_path: str,
    report: Dict[str, Any],
    current_manifest: Dict[str, Any]
) -> Dict[str, Any]:
    """Back up and refresh a baseline, recording missing/returned ROM observations."""
    output = Path(manifest_path).resolve()
    if str(output) != report.get("baseline_manifest"):
        raise ValueError("Reconciliation report does not match the manifest being updated")
    root = Path(library_root).resolve(strict=True)
    if not root.is_dir() or str(root) != report.get("library_root"):
        raise ValueError("Library root changed during reconciliation")

    signature = report.get("baseline_signature", {})
    current_stat = output.stat()
    if (
        current_stat.st_size != signature.get("size")
        or current_stat.st_mtime_ns != signature.get("modified_ns")
    ):
        raise RuntimeError("Baseline manifest changed after comparison; run the comparison again")

    current_manifest = _validate_manifest(current_manifest)
    previous_manifest = _validate_manifest(json.loads(output.read_text(encoding="utf-8")))
    now = current_manifest["generated_at"]
    history_path = _history_path(output)
    history = _load_missing_history(history_path)
    latest_by_path: Dict[str, Dict[str, Any]] = {}
    for event in history:
        latest_by_path[event["path"].replace("\\", "/").casefold()] = event

    present_paths = {
        record["path"].replace("\\", "/").casefold(): record
        for record in current_manifest["files"]
    }
    history_additions = []
    for missing_record in report["missing"]:
        path_key = missing_record["path"].replace("\\", "/").casefold()
        latest = latest_by_path.get(path_key)
        if latest and latest["event"] == "missing":
            continue
        event = {
            "event": "missing",
            "path": missing_record["path"],
            "observed_at": now,
            "baseline_generated_at": previous_manifest.get("generated_at"),
            "record": missing_record,
        }
        history_additions.append(event)
        latest_by_path[path_key] = event

    for path_key, latest in list(latest_by_path.items()):
        if latest["event"] == "missing" and path_key in present_paths:
            event = {
                "event": "returned",
                "path": present_paths[path_key]["path"],
                "observed_at": now,
                "missing_observed_at": latest["observed_at"],
            }
            history_additions.append(event)
            latest_by_path[path_key] = event

    if output.exists():
        backup_path = output.with_name(f"{output.name}.bak")
        _atomic_copy(output, backup_path)
    else:
        raise FileNotFoundError(f"Baseline manifest does not exist: {output}")

    if history_additions or not history_path.exists():
        _atomic_write_jsonl(history_path, history + history_additions)

    _atomic_write_json(output, current_manifest)
    return {
        "manifest_path": str(output),
        "backup_path": str(backup_path),
        "missing_history_path": str(history_path),
        "history_events_added": len(history_additions),
    }


def generate_library_manifest(
    library_root: str,
    output_path: str,
    scanner: Optional[RomScanner] = None,
    progress_cb: Optional[Callable[[int, str], None]] = None
) -> Dict[str, Any]:
    """Scan a ROM library and atomically write its inventory as JSON."""
    manifest = _scan_library(library_root, scanner, progress_cb)
    root = Path(library_root).resolve()
    output = Path(output_path).resolve()
    output_key = os.path.normcase(str(output))
    manifest["files"] = [
        record for record in manifest["files"]
        if os.path.normcase(str(root / Path(record["path"]))) != output_key
    ]

    _atomic_write_json(output, manifest)

    return manifest
