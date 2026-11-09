import re
from collections import defaultdict
from typing import List, Dict, Callable, Optional, Set
from core.models import RomFile, DuplicateGroup
from core.hasher import RomHasher
from core.rom_parser import RomParser

class RomDeduper:
    """
    Identifies duplicate ROMs using configurable strategies:
    - Exact hash / CRC (inner archive and byte content)
    - Cartridge GameCode / Serial (catches regional titles like Avatar / Biohazard)
    - Scraped gamelist.xml titles
    - Canonical filename matching
    """

    @staticmethod
    def score_rom_quality(rom: RomFile) -> float:
        score = 100.0
        if rom.is_verified:
            score += 50.0
        if "verified" in rom.tags:
            score += 20.0
        if rom.revision:
            try:
                score += float(re.search(r'\d+', rom.revision).group(0)) * 5.0
            except Exception:
                score += 5.0
        if "bad_dump" in rom.tags:
            score -= 50.0
        if "beta" in rom.tags:
            score -= 25.0
        if "prototype" in rom.tags:
            score -= 25.0
        if "demo" in rom.tags:
            score -= 30.0
        if "hack" in rom.tags:
            score -= 10.0
            
        return score

    @classmethod
    def find_duplicates_by_hash(
        cls,
        roms: List[RomFile],
        hash_algo: str = "fast_md5",
        progress_cb: Optional[Callable[[int, int, str], None]] = None
    ) -> List[DuplicateGroup]:
        """
        Groups ROMs with identical content.
        Uses inner CRC32 when available (solves different ZIP container compressions),
        or falls back to hash algorithm.
        """
        crc_groups = defaultdict(list)
        unhashed_roms = []

        for rom in roms:
            if rom.crc:
                crc_groups[rom.crc.lower()].append(rom)
            else:
                unhashed_roms.append(rom)

        # For remaining files without CRC, group by size first
        size_groups = defaultdict(list)
        for rom in unhashed_roms:
            size_groups[rom.size_bytes].append(rom)

        candidate_roms = []
        for size, group in size_groups.items():
            if len(group) > 1:
                candidate_roms.extend(group)

        # Hash candidate collisions
        total_candidates = len(candidate_roms)
        hash_groups = defaultdict(list)

        for idx, rom in enumerate(candidate_roms):
            if not rom.file_hash:
                if hash_algo == "fast_md5":
                    rom.file_hash = RomHasher.get_sample_hash(rom.path)
                elif hash_algo == "sha256":
                    rom.file_hash = RomHasher.get_full_hash(rom.path, algo="sha256")
                else:
                    rom.file_hash = RomHasher.get_full_hash(rom.path, algo="md5")

            hash_groups[rom.file_hash].append(rom)
            if progress_cb and (idx % 10 == 0 or idx == total_candidates - 1):
                progress_cb(idx + 1, total_candidates, rom.filename)

        duplicate_groups: List[DuplicateGroup] = []

        # 1. Build from CRC matches
        for crc_val, group in crc_groups.items():
            if len(group) > 1:
                sorted_files = sorted(group, key=cls.score_rom_quality, reverse=True)
                wasted = sum(f.size_bytes for f in sorted_files[1:])
                duplicate_groups.append(
                    DuplicateGroup(
                        group_id=f"crc_{crc_val[:8]}",
                        match_type="hash",
                        canonical_title=sorted_files[0].canonical_title or sorted_files[0].filename,
                        system=sorted_files[0].system,
                        files=sorted_files,
                        recommended_keep=sorted_files[0].path,
                        total_wasted_bytes=wasted
                    )
                )

        # 2. Build from file hash matches
        for f_hash, group in hash_groups.items():
            if len(group) > 1 and not f_hash.startswith("error"):
                # Avoid duplicates already grouped by CRC
                existing_paths = {f.path for g in duplicate_groups for f in g.files}
                filtered_group = [f for f in group if f.path not in existing_paths]
                if len(filtered_group) > 1:
                    sorted_files = sorted(filtered_group, key=cls.score_rom_quality, reverse=True)
                    wasted = sum(f.size_bytes for f in sorted_files[1:])
                    duplicate_groups.append(
                        DuplicateGroup(
                            group_id=f"hash_{f_hash[:12]}",
                            match_type="hash",
                            canonical_title=sorted_files[0].canonical_title or sorted_files[0].filename,
                            system=sorted_files[0].system,
                            files=sorted_files,
                            recommended_keep=sorted_files[0].path,
                            total_wasted_bytes=wasted
                        )
                    )

        return duplicate_groups

    @classmethod
    def find_duplicates_by_serial(
        cls,
        roms: List[RomFile]
    ) -> List[DuplicateGroup]:
        """
        Groups ROMs by cartridge base serial (e.g. GBA GameCode 'BQZ' for Avatar).
        Catches regional titles that have completely different localized names.
        """
        serial_groups = defaultdict(list)
        for rom in roms:
            if rom.base_game_id:
                disc_key = rom.disc.lower() if rom.disc else "nodisc"
                key = (rom.system.lower(), rom.base_game_id.upper(), disc_key)
                serial_groups[key].append(rom)

        duplicate_groups: List[DuplicateGroup] = []
        for (system, base_id, disc), group in serial_groups.items():
            if len(group) > 1:
                sorted_files = sorted(group, key=cls.score_rom_quality, reverse=True)
                wasted = sum(f.size_bytes for f in sorted_files[1:])
                duplicate_groups.append(
                    DuplicateGroup(
                        group_id=f"serial_{system}_{base_id}_{disc}",
                        match_type="serial",
                        canonical_title=sorted_files[0].canonical_title,
                        system=system,
                        files=sorted_files,
                        recommended_keep=sorted_files[0].path,
                        total_wasted_bytes=wasted
                    )
                )

        return duplicate_groups

    @classmethod
    def find_duplicates_by_gamelist(
        cls,
        roms: List[RomFile]
    ) -> List[DuplicateGroup]:
        """
        Groups ROMs by scraped name in gamelist.xml.
        """
        gamelist_groups = defaultdict(list)
        for rom in roms:
            if rom.in_gamelist and rom.gamelist_name:
                clean_name = re.sub(r'[^a-zA-Z0-9]', '', rom.gamelist_name).lower()
                disc_key = rom.disc.lower() if rom.disc else "nodisc"
                key = (rom.system.lower(), clean_name, disc_key)
                gamelist_groups[key].append(rom)

        duplicate_groups: List[DuplicateGroup] = []
        for (system, name_slug, disc), group in gamelist_groups.items():
            if len(group) > 1:
                sorted_files = sorted(group, key=cls.score_rom_quality, reverse=True)
                wasted = sum(f.size_bytes for f in sorted_files[1:])
                duplicate_groups.append(
                    DuplicateGroup(
                        group_id=f"gamelist_{system}_{name_slug[:16]}_{disc}",
                        match_type="gamelist",
                        canonical_title=sorted_files[0].gamelist_name or sorted_files[0].canonical_title,
                        system=system,
                        files=sorted_files,
                        recommended_keep=sorted_files[0].path,
                        total_wasted_bytes=wasted
                    )
                )

        return duplicate_groups

    @classmethod
    def find_duplicates_by_title(
        cls,
        roms: List[RomFile]
    ) -> List[DuplicateGroup]:
        title_groups = defaultdict(list)
        for rom in roms:
            slug = RomParser.parse_filename(rom.filename)['title_slug']
            if not slug:
                continue
            disc_key = rom.disc.lower() if rom.disc else "nodisc"
            key = (rom.system.lower(), slug, disc_key)
            title_groups[key].append(rom)

        duplicate_groups: List[DuplicateGroup] = []
        for (system, slug, disc), group in title_groups.items():
            if len(group) > 1:
                sorted_files = sorted(group, key=cls.score_rom_quality, reverse=True)
                wasted = sum(f.size_bytes for f in sorted_files[1:])
                duplicate_groups.append(
                    DuplicateGroup(
                        group_id=f"title_{system}_{slug}_{disc}",
                        match_type="title",
                        canonical_title=sorted_files[0].canonical_title,
                        system=system,
                        files=sorted_files,
                        recommended_keep=sorted_files[0].path,
                        total_wasted_bytes=wasted
                    )
                )

        return duplicate_groups
