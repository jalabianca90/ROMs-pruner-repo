import os
from typing import Any, Callable, Dict, List, Optional, Set, Tuple

from core.actions import ActionEngine
from core.models import PipelineConfig, RomFile
from core.pruner_1g1r import OneGOneRPruner
from core.rom_parser import RomParser
from core.scanner import RomScanner

DEFAULT_UNWANTED_TAGS: Set[str] = {
    "beta",
    "proto",
    "prototype",
    "demo",
    "sample",
    "promo",
    "kiosk",
    "pirate",
    "hack",
    "bios",
    "program",
    "test",
}


class ComparisonCancelled(Exception):
    """Raised when a directory comparison is cancelled cooperatively."""


class DirectoryComparator:
    """
    Read-only comparator for two ROM directories across different storage devices.
    Groups ROMs by system, matches them by normalized title/filename/CRC,
    flags unwanted ROMs, and computes default algorithmic transfer/prune decisions.
    """

    def __init__(
        self,
        scanner: Optional[RomScanner] = None,
        config: Optional[PipelineConfig] = None,
    ):
        self.scanner = scanner
        self.config = config or PipelineConfig(source_path="")

    def _get_scanner(self, match_by: str) -> RomScanner:
        if self.scanner is not None:
            return self.scanner
        return RomScanner(inspect_archives=(match_by == "crc"))

    @staticmethod
    def _normalize_system(system: str, system_mapping: Dict[str, str]) -> str:
        key = (system or "unknown").strip().lower()
        return system_mapping.get(key, key)

    @staticmethod
    def _match_key(rom: RomFile, match_by: str) -> str:
        if match_by == "filename":
            return rom.filename.lower()
        if match_by == "crc":
            return (rom.crc or rom.filename).lower()
        # Default: normalized canonical title
        title = (rom.canonical_title or os.path.splitext(rom.filename)[0]).strip().lower()
        return title

    @staticmethod
    def _is_unwanted(rom: RomFile, unwanted_tags: Set[str]) -> bool:
        if not unwanted_tags:
            return False
        rom_tags = {t.lower() for t in rom.tags}
        if rom_tags & unwanted_tags:
            return True
        lower_name = rom.filename.lower()
        return any(f"({tag}" in lower_name or f"[{tag}" in lower_name for tag in unwanted_tags)

    @staticmethod
    def _serialize_rom(rom: Optional[RomFile]) -> Optional[Dict[str, Any]]:
        if rom is None:
            return None
        return {
            "path": rom.path,
            "filename": rom.filename,
            "extension": rom.extension,
            "system": rom.system,
            "size_bytes": rom.size_bytes,
            "canonical_title": rom.canonical_title,
            "regions": rom.regions,
            "revision": rom.revision,
            "tags": rom.tags,
            "score": rom.score,
            "crc": rom.crc,
        }

    def _decide_action(
        self,
        status: str,
        rom_a: Optional[RomFile],
        rom_b: Optional[RomFile],
        unwanted_a: bool,
        unwanted_b: bool,
        master: Optional[str],
        mode: str,
    ) -> Tuple[str, str]:
        if status == "identical":
            if unwanted_a and unwanted_b:
                return "delete_both", "Flagged unwanted in both directories"
            return "skip", "Identical in both directories"

        if status == "only_a":
            if unwanted_a:
                return "delete_a", "Flagged unwanted in A"
            if master == "b" and mode == "mirror":
                return "delete_a", "Mirroring Master B (not present in B)"
            if master == "a":
                return "copy_a_to_b", "Present in Master A, missing in B"
            return "copy_a_to_b", "Unique to A"

        if status == "only_b":
            if unwanted_b:
                return "delete_b", "Flagged unwanted in B"
            if master == "a" and mode == "mirror":
                return "delete_b", "Mirroring Master A (not present in A)"
            if master == "b":
                return "copy_b_to_a", "Present in Master B, missing in A"
            return "copy_b_to_a", "Unique to B"

        # status == "conflict"
        if unwanted_a and unwanted_b:
            return "delete_both", "Both variants flagged unwanted"
        if unwanted_a and not unwanted_b:
            return "replace_a_with_b", "A is unwanted; B is preferred"
        if unwanted_b and not unwanted_a:
            return "replace_b_with_a", "B is unwanted; A is preferred"

        if master == "a":
            return "replace_b_with_a", "Master A wins conflict"
        if master == "b":
            return "replace_a_with_b", "Master B wins conflict"

        # No master set: use 1G1R score
        score_a = rom_a.score if rom_a else 0.0
        score_b = rom_b.score if rom_b else 0.0
        if score_a >= score_b:
            return "replace_b_with_a", f"A scored higher ({score_a:.1f} vs {score_b:.1f})"
        return "replace_a_with_b", f"B scored higher ({score_b:.1f} vs {score_a:.1f})"

    def compare(
        self,
        dir_a: str,
        dir_b: str,
        master: Optional[str] = None,
        system_masters: Optional[Dict[str, str]] = None,
        system_mapping: Optional[Dict[str, str]] = None,
        mode: str = "merge",
        match_by: str = "normalized",
        unwanted_tags: Optional[List[str]] = None,
        progress_cb: Optional[Callable[[str, int, str], None]] = None,
        cancel_event: Optional[Any] = None,
        use_cache: bool = True,
    ) -> Dict[str, Any]:
        if not os.path.isdir(dir_a):
            raise ValueError(f"Directory A does not exist: {dir_a}")
        if not os.path.isdir(dir_b):
            raise ValueError(f"Directory B does not exist: {dir_b}")

        norm_mapping = {k.strip().lower(): v.strip().lower() for k, v in (system_mapping or {}).items()}
        norm_sys_masters = {k.strip().lower(): v.strip().lower() for k, v in (system_masters or {}).items()}
        unwanted_set = {t.strip().lower() for t in unwanted_tags} if unwanted_tags is not None else DEFAULT_UNWANTED_TAGS

        scanner = self._get_scanner(match_by)
        compute_crc = (match_by == "crc")

        if progress_cb:
            progress_cb("Scanning Directory A", 0, dir_a)
        roms_a = scanner.scan_directory(
            dir_a,
            progress_cb=(lambda c, f: progress_cb("Scanning Directory A", c, f)) if progress_cb else None,
            cancel_event=cancel_event,
            compute_crc=compute_crc,
            use_cache=use_cache,
        )
        if cancel_event and cancel_event.is_set():
            raise ComparisonCancelled("Comparison cancelled during Directory A scan.")

        if progress_cb:
            progress_cb("Scanning Directory B", 0, dir_b)
        roms_b = scanner.scan_directory(
            dir_b,
            progress_cb=(lambda c, f: progress_cb("Scanning Directory B", c, f)) if progress_cb else None,
            cancel_event=cancel_event,
            compute_crc=compute_crc,
            use_cache=use_cache,
        )
        if cancel_event and cancel_event.is_set():
            raise ComparisonCancelled("Comparison cancelled during Directory B scan.")

        if progress_cb:
            progress_cb("Matching & Scoring", len(roms_a) + len(roms_b), "Comparing titles and scoring variants...")

        for idx, rom in enumerate(roms_a + roms_b, start=1):
            if cancel_event and cancel_event.is_set():
                raise ComparisonCancelled("Comparison cancelled during scoring.")
            parsed = RomParser.parse_filename(rom.filename)
            rom.canonical_title = parsed["canonical_title"]
            rom.regions = parsed["regions"]
            rom.revision = parsed["revision"]
            rom.disc = parsed["disc"]
            rom.tags = parsed["tags"]
            rom.score = OneGOneRPruner.calculate_score(rom, self.config)
            if progress_cb and idx % 200 == 0:
                progress_cb("Matching & Scoring", idx, rom.filename)

        # Group by normalized system -> match_key -> best RomFile
        grouped_a: Dict[str, Dict[str, RomFile]] = {}
        grouped_b: Dict[str, Dict[str, RomFile]] = {}

        for rom in roms_a:
            sys_name = self._normalize_system(rom.system, norm_mapping)
            key = self._match_key(rom, match_by)
            bucket = grouped_a.setdefault(sys_name, {})
            if key not in bucket or rom.score > bucket[key].score:
                bucket[key] = rom

        for rom in roms_b:
            sys_name = self._normalize_system(rom.system, norm_mapping)
            key = self._match_key(rom, match_by)
            bucket = grouped_b.setdefault(sys_name, {})
            if key not in bucket or rom.score > bucket[key].score:
                bucket[key] = rom

        all_systems = sorted(set(grouped_a.keys()) | set(grouped_b.keys()))
        entries: List[Dict[str, Any]] = []
        systems_summary: Dict[str, Dict[str, Any]] = {}

        totals = {
            "count_a": len(roms_a),
            "count_b": len(roms_b),
            "size_a_bytes": sum(r.size_bytes for r in roms_a),
            "size_b_bytes": sum(r.size_bytes for r in roms_b),
            "identical": 0,
            "conflict": 0,
            "only_a": 0,
            "only_b": 0,
            "unwanted": 0,
        }

        for sys_name in all_systems:
            sys_master = norm_sys_masters.get(sys_name, master)
            map_a = grouped_a.get(sys_name, {})
            map_b = grouped_b.get(sys_name, {})
            all_keys = sorted(set(map_a.keys()) | set(map_b.keys()))

            sys_stats = {
                "master": sys_master,
                "count_a": len(map_a),
                "count_b": len(map_b),
                "size_a_bytes": sum(r.size_bytes for r in map_a.values()),
                "size_b_bytes": sum(r.size_bytes for r in map_b.values()),
                "identical": 0,
                "conflict": 0,
                "only_a": 0,
                "only_b": 0,
                "unwanted": 0,
            }

            for key in all_keys:
                rom_a = map_a.get(key)
                rom_b = map_b.get(key)

                if rom_a and rom_b:
                    same_file = (
                        rom_a.size_bytes == rom_b.size_bytes
                        and (
                            (rom_a.crc and rom_b.crc and rom_a.crc == rom_b.crc)
                            or rom_a.filename.lower() == rom_b.filename.lower()
                        )
                    )
                    status = "identical" if same_file else "conflict"
                elif rom_a:
                    status = "only_a"
                else:
                    status = "only_b"

                unwanted_a = self._is_unwanted(rom_a, unwanted_set) if rom_a else False
                unwanted_b = self._is_unwanted(rom_b, unwanted_set) if rom_b else False

                action, reason = self._decide_action(
                    status, rom_a, rom_b, unwanted_a, unwanted_b, sys_master, mode
                )

                sys_stats[status] += 1
                totals[status] += 1
                if unwanted_a or unwanted_b:
                    sys_stats["unwanted"] += 1
                    totals["unwanted"] += 1

                entries.append(
                    {
                        "id": f"{sys_name}::{key}",
                        "system": sys_name,
                        "key": key,
                        "status": status,
                        "rom_a": self._serialize_rom(rom_a),
                        "rom_b": self._serialize_rom(rom_b),
                        "unwanted_a": unwanted_a,
                        "unwanted_b": unwanted_b,
                        "recommended_action": action,
                        "reason": reason,
                    }
                )

            systems_summary[sys_name] = sys_stats

        return {
            "dir_a": dir_a,
            "dir_b": dir_b,
            "free_space_a_bytes": ActionEngine.get_free_space(dir_a),
            "free_space_b_bytes": ActionEngine.get_free_space(dir_b),
            "mode": mode,
            "match_by": match_by,
            "master": master,
            "summary": totals,
            "systems": systems_summary,
            "entries": entries,
        }
