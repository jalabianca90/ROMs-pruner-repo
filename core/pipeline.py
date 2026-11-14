import os
from typing import List, Dict, Callable, Optional, Set, Any
from core.models import (
    RomFile, DuplicateGroup, OneGOneRGroup, GamelistIssue,
    ActionItem, ActionPlan, PipelineConfig, DecisionCluster
)
from core.scanner import RomScanner
from core.deduper import RomDeduper
from core.pruner_1g1r import OneGOneRPruner
from core.gamelist import GamelistManager
from core.dat_engine import DatEngine
from core.actions import ActionEngine

class PipelineOrchestrator:
    """
    Coordinates the multi-stage curation pipeline:
    Scan -> Database Audit -> Duplicate Detection -> 1G1R -> Gamelist Audit -> Plan Generation -> Execution
    """

    def __init__(self, config: PipelineConfig):
        self.config = config
        self.scanner = RomScanner(inspect_archives=config.inspect_archives)
        self.dat_engine = DatEngine(custom_dat_dir=config.custom_dat_dir)
        self.scanned_roms: List[RomFile] = []
        self.duplicate_groups: List[DuplicateGroup] = []
        self.oneg_groups: List[OneGOneRGroup] = []
        self.gamelist_issues: List[GamelistIssue] = []
        self.mislabeled_items: List[Dict[str, Any]] = []
        self.action_plan: Optional[ActionPlan] = None

    def run(
        self,
        progress_cb: Optional[Callable[[str, int, int, str], None]] = None
    ) -> ActionPlan:
        stages = ["Scan", "Database Audit", "Duplicates", "1G1R", "Gamelist", "Consolidate"]
        total_stages = len(stages)

        # Stage 1: Scanning
        if progress_cb:
            progress_cb("Scan", 1, total_stages, f"Scanning {self.config.source_path}...")

        def scan_callback(count: int, msg: str):
            if progress_cb:
                progress_cb("Scan", 1, total_stages, f"Indexed {count} ROMs ({msg})")

        self.scanned_roms = self.scanner.scan_directory(
            root_dir=self.config.source_path,
            selected_systems=self.config.selected_systems if self.config.selected_systems else None,
            max_depth=self.config.search_depth,
            progress_cb=scan_callback
        )

        # Stage 2: Database Audit (No-Intro / Libretro RDB)
        if self.config.run_database_audit:
            if progress_cb:
                progress_cb("Database Audit", 2, total_stages, "Auditing ROMs against official databases...")

            verified_count = 0
            for idx, rom in enumerate(self.scanned_roms):
                rec = self.dat_engine.lookup_rom(
                    system=rom.system,
                    crc=rom.crc,
                    serial=rom.game_code
                )
                if rec:
                    rom.is_verified = True
                    rom.official_name = rec.official_name
                    if rec.base_game_id and not rom.base_game_id:
                        rom.base_game_id = rec.base_game_id

                    # Check for mislabeling
                    stem = os.path.splitext(rom.filename)[0]
                    # Also compare inner filename if present
                    inner_stem = os.path.splitext(rom.inner_filename)[0] if rom.inner_filename else None
                    if stem != rec.official_name and inner_stem != rec.official_name:
                        rom.is_mislabeled = True
                        self.mislabeled_items.append({
                            "current_name": rom.filename,
                            "official_name": rec.official_name,
                            "system": rom.system,
                            "path": rom.path,
                            "crc": rom.crc
                        })

                    verified_count += 1

                if progress_cb and (idx % 50 == 0 or idx == len(self.scanned_roms) - 1):
                    progress_cb("Database Audit", 2, total_stages, f"Checked {idx + 1}/{len(self.scanned_roms)}: {verified_count} verified")
        else:
            if progress_cb:
                progress_cb("Database Audit", 2, total_stages, "Skipping database audit...")

        # Stage 3: Deduplication
        if self.config.run_dedup:
            if progress_cb:
                progress_cb("Duplicates", 3, total_stages, "Analyzing duplicates...")

            def dedup_callback(curr: int, tot: int, filename: str):
                if progress_cb:
                    progress_cb("Duplicates", 3, total_stages, f"Hashing {curr}/{tot}: {filename}")

            # 1. Exact Hash / CRC
            if self.config.dedup_strategy in ("hash", "both"):
                hash_dups = RomDeduper.find_duplicates_by_hash(
                    self.scanned_roms,
                    hash_algo=self.config.hash_algorithm,
                    progress_cb=dedup_callback
                )
                self.duplicate_groups.extend(hash_dups)

            # 2. Cartridge Serial (catches regional titles like Avatar / Biohazard)
            if self.config.match_by_serial:
                serial_dups = RomDeduper.find_duplicates_by_serial(self.scanned_roms)
                existing_ids = {g.group_id for g in self.duplicate_groups}
                for sd in serial_dups:
                    if sd.group_id not in existing_ids:
                        self.duplicate_groups.append(sd)

            # 3. Gamelist Scraped Title
            if self.config.match_by_gamelist:
                game_dups = RomDeduper.find_duplicates_by_gamelist(self.scanned_roms)
                existing_ids = {g.group_id for g in self.duplicate_groups}
                for gd in game_dups:
                    if gd.group_id not in existing_ids:
                        self.duplicate_groups.append(gd)

            # 4. Canonical Filename Matching
            if self.config.dedup_strategy in ("title", "both"):
                title_dups = RomDeduper.find_duplicates_by_title(self.scanned_roms)
                existing_ids = {g.group_id for g in self.duplicate_groups}
                for td in title_dups:
                    if td.group_id not in existing_ids:
                        self.duplicate_groups.append(td)
        else:
            if progress_cb:
                progress_cb("Duplicates", 3, total_stages, "Skipping deduplication...")

        # Stage 4: 1G1R Pruning
        if self.config.run_1g1r:
            if progress_cb:
                progress_cb("1G1R", 4, total_stages, "Applying 1G1R regional & revision filters...")
            self.oneg_groups = OneGOneRPruner.process_1g1r(self.scanned_roms, self.config)
        else:
            if progress_cb:
                progress_cb("1G1R", 4, total_stages, "Skipping 1G1R filtering...")

        # Stage 5: Gamelist Audit
        if self.config.run_gamelist_audit:
            if progress_cb:
                progress_cb("Gamelist", 5, total_stages, "Auditing gamelist.xml metadata...")
            systems = {r.system for r in self.scanned_roms if r.system != "Unknown"}
            for sys_name in systems:
                sys_dir = os.path.join(self.config.source_path, sys_name)
                if os.path.isdir(sys_dir):
                    issues = GamelistManager.audit_system(sys_dir, sys_name)
                    self.gamelist_issues.extend(issues)
        else:
            if progress_cb:
                progress_cb("Gamelist", 5, total_stages, "Skipping gamelist audit...")

        # Stage 6: Consolidate Plan
        if progress_cb:
            progress_cb("Consolidate", 6, total_stages, "Consolidating action items...")

        plan = self._consolidate_plan()
        self.action_plan = plan

        if progress_cb:
            progress_cb("Complete", 6, total_stages, "Analysis complete.")

        return plan

    def _consolidate_plan(self) -> ActionPlan:
        items_map: Dict[str, ActionItem] = {}
        rom_by_path = {r.path: r for r in self.scanned_roms}

        # 1. Process Duplicates
        for group in self.duplicate_groups:
            keep_path = group.recommended_keep
            for rom in group.files:
                if rom.path == keep_path:
                    continue
                if rom.path not in items_map:
                    items_map[rom.path] = ActionItem(
                        source_path=rom.path,
                        target_path=None,
                        action=self.config.action_mode if self.config.action_mode != "dry_run" else "quarantine",
                        reason=f"Duplicate ({group.match_type} match with {os.path.basename(keep_path)})",
                        size_bytes=rom.size_bytes,
                        filename=rom.filename,
                        official_name=rom.official_name
                    )

        # 2. Process 1G1R
        for group in self.oneg_groups:
            keep_path = group.recommended_keep
            for prune_p in group.prune_paths:
                if prune_p not in items_map and prune_p in rom_by_path:
                    rom = rom_by_path[prune_p]
                    items_map[prune_p] = ActionItem(
                        source_path=prune_p,
                        target_path=None,
                        action=self.config.action_mode if self.config.action_mode != "dry_run" else "quarantine",
                        reason=f"1G1R prune (Preferred version: {os.path.basename(keep_path)})",
                        size_bytes=rom.size_bytes,
                        filename=rom.filename,
                        official_name=rom.official_name
                    )

        total_saved = sum(item.size_bytes for item in items_map.values())
        verified_count = sum(1 for r in self.scanned_roms if r.is_verified)
        
        return ActionPlan(
            total_scanned=len(self.scanned_roms),
            total_duplicates_found=sum(len(g.files) - 1 for g in self.duplicate_groups),
            total_pruned_1g1r=sum(len(g.prune_paths) for g in self.oneg_groups),
            total_verified_dats=verified_count,
            total_mislabeled=len(self.mislabeled_items),
            total_space_saved_bytes=total_saved,
            items=list(items_map.values()),
            duplicate_groups=self.duplicate_groups,
            oneg_groups=self.oneg_groups,
            gamelist_issues=self.gamelist_issues,
            mislabeled_items=self.mislabeled_items
        )
