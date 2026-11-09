import re
from collections import defaultdict
from typing import List, Dict, Optional, Set
from core.models import RomFile, OneGOneRGroup, PipelineConfig
from core.rom_parser import RomParser

class OneGOneRPruner:
    """
    1G1R (1 Game 1 ROM) Curation Engine.
    Filters regional duplicates, beta builds, and older revisions to leave
    the definitive version of each game per system.
    Supports clustering by cartridge base serial (e.g. GBA GameCode) and gamelist.xml names.
    """

    @classmethod
    def calculate_score(cls, rom: RomFile, config: PipelineConfig) -> float:
        score = 0.0

        # Official verification bonus
        if rom.is_verified:
            score += 150.0

        # 1. Region Scoring
        region_priorities = {r.upper(): (len(config.region_priority) - idx) * 200
                             for idx, r in enumerate(config.region_priority)}
        
        best_region_score = 0.0
        if rom.regions:
            for reg in rom.regions:
                reg_score = region_priorities.get(reg.upper(), 50.0)
                if reg_score > best_region_score:
                    best_region_score = reg_score
        else:
            best_region_score = 25.0  # Unknown region
        score += best_region_score

        # 2. Revision Scoring
        if config.prioritize_revisions and rom.revision:
            try:
                digits = re.search(r'\d+', rom.revision)
                if digits:
                    score += float(digits.group(0)) * 50.0
                else:
                    score += 20.0
            except Exception:
                score += 10.0

        # 3. Verified Dump Bonus
        if "verified" in rom.tags:
            score += 100.0

        # 4. Filter Tags / Penalties
        if config.exclude_betas and "beta" in rom.tags:
            score -= 10000.0
        if config.exclude_prototypes and "prototype" in rom.tags:
            score -= 10000.0
        if config.exclude_demos and "demo" in rom.tags:
            score -= 8000.0
        if config.exclude_unlicensed and "unlicensed" in rom.tags:
            score -= 5000.0
        if "bad_dump" in rom.tags:
            score -= 15000.0

        return score

    @classmethod
    def process_1g1r(
        cls,
        roms: List[RomFile],
        config: PipelineConfig
    ) -> List[OneGOneRGroup]:
        """
        Groups games by canonical identity and identifies the single best version to retain.
        Preserves separate discs for multi-disc titles.
        """
        grouped = defaultdict(list)
        for rom in roms:
            disc_key = rom.disc.lower() if rom.disc else "single"

            # 1. Match by Cartridge Serial / GameCode if available (e.g. GBA BQZE & BQZP -> BQZ)
            if config.match_by_serial and rom.base_game_id:
                key = (rom.system.lower(), f"serial_{rom.base_game_id.upper()}", disc_key)
            # 2. Match by Gamelist name if available
            elif config.match_by_gamelist and rom.in_gamelist and rom.gamelist_name:
                slug_g = re.sub(r'[^a-zA-Z0-9]', '', rom.gamelist_name).lower()
                key = (rom.system.lower(), f"gamelist_{slug_g}", disc_key)
            # 3. Match by canonical filename title
            else:
                meta = RomParser.parse_filename(rom.filename)
                slug = meta['title_slug']
                if not slug:
                    continue
                key = (rom.system.lower(), f"title_{slug}", disc_key)

            grouped[key].append(rom)

        oneg_groups: List[OneGOneRGroup] = []
        for (system, group_key, disc), group in grouped.items():
            if len(group) > 1:
                # Calculate scores for all candidates
                for rom in group:
                    rom.score = cls.calculate_score(rom, config)

                # Sort by score descending (highest quality first)
                sorted_group = sorted(group, key=lambda r: r.score, reverse=True)
                recommended_keep = sorted_group[0].path
                prune_paths = [r.path for r in sorted_group[1:]]

                # Determine best canonical title to display
                display_title = (
                    sorted_group[0].official_name or 
                    sorted_group[0].gamelist_name or 
                    sorted_group[0].canonical_title or 
                    sorted_group[0].filename
                )

                oneg_groups.append(
                    OneGOneRGroup(
                        group_id=f"1g1r_{system}_{group_key}_{disc}",
                        canonical_title=display_title,
                        system=system,
                        files=sorted_group,
                        recommended_keep=recommended_keep,
                        prune_paths=prune_paths
                    )
                )

        return oneg_groups
