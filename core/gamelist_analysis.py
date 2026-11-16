import os
import unicodedata
import xml.etree.ElementTree as ET
from pathlib import Path, PurePosixPath
from typing import Any, Dict, List

from core.gamelist import GamelistManager
from core.rom_parser import RomParser


def _normalized_title(value: str) -> str:
    normalized = unicodedata.normalize("NFKC", value).casefold()
    return "".join(character for character in normalized if character.isalnum())


def _entry_metadata(game: ET.Element, index: int, relative_path: str) -> Dict[str, Any]:
    name_node = game.find("name")
    name = name_node.text.strip() if name_node is not None and name_node.text else None
    sources = sorted({
        source.strip()
        for scrap in game.findall("scrap")
        if (source := scrap.get("name")) and source.strip()
    })
    return {
        "entry": index,
        "path": relative_path,
        "name": name,
        "sources": sources,
    }


def _duplicate_groups(entries: List[Dict[str, Any]], key_name: str) -> List[Dict[str, Any]]:
    grouped: Dict[str, List[Dict[str, Any]]] = {}
    for entry in entries:
        key = entry[key_name]
        if key:
            grouped.setdefault(key, []).append(entry)

    groups = []
    for group in grouped.values():
        if len(group) < 2:
            continue
        groups.append({
            "entries": [
                {key: entry[key] for key in ("entry", "path", "name", "sources")}
                for entry in group
            ],
            "entry_count": len(group),
        })
    groups.sort(key=lambda group: (
        group["entries"][0]["path"].casefold(),
        (group["entries"][0]["name"] or "").casefold(),
    ))
    return groups


def _possible_duplicate_title_groups(entries: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    grouped_keys: Dict[str, List[int]] = {}
    for index, entry in enumerate(entries):
        for key in (entry["title_key"], entry["filename_title_key"]):
            if key:
                grouped_keys.setdefault(key, []).append(index)

    parents = list(range(len(entries)))

    def find(index: int) -> int:
        while parents[index] != index:
            parents[index] = parents[parents[index]]
            index = parents[index]
        return index

    for matching_entries in grouped_keys.values():
        if len({entries[index]["path_key"] for index in matching_entries}) < 2:
            continue
        first = matching_entries[0]
        for index in matching_entries[1:]:
            first_root = find(first)
            entry_root = find(index)
            if first_root != entry_root:
                parents[entry_root] = first_root

    components: Dict[int, List[Dict[str, Any]]] = {}
    for index, entry in enumerate(entries):
        components.setdefault(find(index), []).append(entry)

    groups = []
    for component in components.values():
        if len({entry["path_key"] for entry in component}) < 2:
            continue
        groups.append({
            "entries": [
                {key: entry[key] for key in ("entry", "path", "name", "sources")}
                for entry in component
            ],
            "entry_count": len(component),
        })
    groups.sort(key=lambda group: (
        (group["entries"][0]["name"] or "").casefold(),
        group["entries"][0]["path"].casefold(),
    ))
    return groups


def analyze_gamelists(
    library_root: Path,
    inventory_records: List[Dict[str, Any]]
) -> Dict[str, Any]:
    """Analyze frontend gamelists as ancillary metadata, without modifying them."""
    root = library_root.resolve()
    inventory_by_path = {
        PurePosixPath(record["path"]).as_posix().casefold(): record
        for record in inventory_records
    }
    reports = []
    warnings = []
    targets = {name.casefold() for name in GamelistManager.TARGET_FILENAMES}

    for current_root, dirs, filenames in os.walk(root):
        dirs.sort(key=str.casefold)
        for filename in sorted(filenames, key=str.casefold):
            if filename.casefold() not in targets:
                continue

            gamelist_path = Path(current_root) / filename
            relative_gamelist = gamelist_path.relative_to(root).as_posix()
            try:
                tree = ET.parse(gamelist_path)
            except (OSError, ET.ParseError) as exc:
                reports.append({
                    "gamelist": relative_gamelist,
                    "system": gamelist_path.parent.name,
                    "parse_error": f"XML parse error: {exc}",
                    "counts": {
                        "listed_present": 0,
                        "listed_missing": 0,
                        "listed_unindexed": 0,
                        "unlisted_roms": 0,
                        "invalid_paths": 0,
                        "parse_errors": 1,
                        "duplicate_path_groups": 0,
                        "duplicate_path_entries": 0,
                        "possible_duplicate_title_groups": 0,
                        "possible_duplicate_title_entries": 0,
                        "possible_duplicate_title_extras": 0,
                    },
                    "listed_present": [],
                    "listed_missing": [],
                    "listed_unindexed": [],
                    "unlisted_roms": [],
                    "invalid_paths": [],
                    "duplicate_paths": [],
                    "possible_duplicate_titles": [],
                })
                warnings.append(f"Could not parse '{relative_gamelist}': {exc}")
                continue

            listed_present = []
            listed_missing = []
            listed_unindexed = []
            invalid_paths = []
            listed_keys = set()
            valid_entries = []
            path_entries = []

            for index, game in enumerate(tree.getroot().findall("game"), start=1):
                path_node = game.find("path")
                if path_node is None or not path_node.text or not path_node.text.strip():
                    continue
                entry_path = path_node.text.strip()
                normalized_entry = entry_path.replace("\\", os.sep).replace("/", os.sep)
                referenced_path = Path(normalized_entry)
                if not referenced_path.is_absolute():
                    referenced_path = gamelist_path.parent / referenced_path
                referenced_path = referenced_path.resolve(strict=False)

                try:
                    relative_path = referenced_path.relative_to(root).as_posix()
                except ValueError:
                    name_node = game.find("name")
                    name = name_node.text.strip() if name_node is not None and name_node.text else None
                    invalid_paths.append({
                        "path": entry_path,
                        "name": name,
                        "reason": "Referenced path resolves outside the ROM library",
                    })
                    continue

                path_key = PurePosixPath(relative_path).as_posix().casefold()
                metadata = _entry_metadata(game, index, relative_path)
                metadata["path_key"] = path_key
                metadata["title_key"] = _normalized_title(metadata["name"] or "")
                filename = PurePosixPath(relative_path).name
                filename_title = RomParser.parse_filename(filename)["canonical_title"]
                metadata["filename_title_key"] = _normalized_title(filename_title)
                valid_entries.append(metadata)
                path_entries.append(metadata)

                listed_keys.add(path_key)
                rom_record = inventory_by_path.get(path_key)
                item = {
                    "path": relative_path,
                    "name": metadata["name"],
                    "indexed": rom_record is not None,
                }
                if referenced_path.is_file():
                    if rom_record is not None:
                        listed_present.append(item)
                    else:
                        listed_unindexed.append(item)
                else:
                    listed_missing.append(item)

            duplicate_paths = _duplicate_groups(path_entries, "path_key")
            possible_duplicate_titles = _possible_duplicate_title_groups(valid_entries)

            scope = gamelist_path.parent
            unlisted_roms = []
            for path_key, record in inventory_by_path.items():
                scanned_path = (root / Path(record["path"])).resolve()
                try:
                    scanned_path.relative_to(scope)
                except ValueError:
                    continue
                if path_key not in listed_keys:
                    unlisted_roms.append({
                        "path": record["path"],
                        "name": record.get("gamelist_name"),
                    })
            unlisted_roms.sort(key=lambda item: item["path"].casefold())

            duplicate_path_entries = sum(
                group["entry_count"] - 1 for group in duplicate_paths
            )
            duplicate_title_entries = sum(
                group["entry_count"] for group in possible_duplicate_titles
            )
            duplicate_title_extras = sum(
                group["entry_count"] - 1 for group in possible_duplicate_titles
            )
            reports.append({
                "gamelist": relative_gamelist,
                "system": gamelist_path.parent.name,
                "counts": {
                    "listed_present": len(listed_present),
                    "listed_missing": len(listed_missing),
                    "listed_unindexed": len(listed_unindexed),
                    "unlisted_roms": len(unlisted_roms),
                    "invalid_paths": len(invalid_paths),
                    "parse_errors": 0,
                    "duplicate_path_groups": len(duplicate_paths),
                    "duplicate_path_entries": duplicate_path_entries,
                    "possible_duplicate_title_groups": len(possible_duplicate_titles),
                    "possible_duplicate_title_entries": duplicate_title_entries,
                    "possible_duplicate_title_extras": duplicate_title_extras,
                },
                "listed_present": listed_present,
                "listed_missing": listed_missing,
                "listed_unindexed": listed_unindexed,
                "unlisted_roms": unlisted_roms,
                "invalid_paths": invalid_paths,
                "duplicate_paths": duplicate_paths,
                "possible_duplicate_titles": possible_duplicate_titles,
            })

    reports.sort(key=lambda item: item["gamelist"].casefold())
    count_keys = (
        "listed_present",
        "listed_missing",
        "listed_unindexed",
        "unlisted_roms",
        "invalid_paths",
        "parse_errors",
        "duplicate_path_groups",
        "duplicate_path_entries",
        "possible_duplicate_title_groups",
        "possible_duplicate_title_entries",
        "possible_duplicate_title_extras",
    )
    return {
        "count": len(reports),
        "counts": {
            key: sum(report["counts"][key] for report in reports)
            for key in count_keys
        },
        "reports": reports,
        "warnings": warnings,
    }
