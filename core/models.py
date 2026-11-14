from dataclasses import dataclass, field, asdict
from typing import List, Dict, Optional, Set, Any
from pathlib import Path

@dataclass
class RomFile:
    path: str
    filename: str
    extension: str
    system: str
    size_bytes: int
    size_mb: float = 0.0
    file_hash: Optional[str] = None
    crc: Optional[str] = None
    inner_filename: Optional[str] = None
    game_code: Optional[str] = None
    base_game_id: Optional[str] = None
    official_name: Optional[str] = None
    is_verified: bool = False
    is_mislabeled: bool = False
    canonical_title: str = ""
    regions: List[str] = field(default_factory=list)
    revision: Optional[str] = None
    disc: Optional[str] = None
    tags: List[str] = field(default_factory=list)
    score: float = 0.0
    in_gamelist: bool = False
    gamelist_name: Optional[str] = None
    
    def __post_init__(self):
        if self.size_mb == 0.0 and self.size_bytes > 0:
            self.size_mb = round(self.size_bytes / (1024 * 1024), 2)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

@dataclass
class DuplicateGroup:
    group_id: str
    match_type: str  # 'hash', 'title', 'serial', 'gamelist'
    canonical_title: str
    system: str
    files: List[RomFile]
    recommended_keep: str  # path of the recommended file to keep
    total_wasted_bytes: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return {
            'group_id': self.group_id,
            'match_type': self.match_type,
            'canonical_title': self.canonical_title,
            'system': self.system,
            'files': [f.to_dict() for f in self.files],
            'recommended_keep': self.recommended_keep,
            'total_wasted_bytes': self.total_wasted_bytes,
            'total_wasted_mb': round(self.total_wasted_bytes / (1024 * 1024), 2)
        }

@dataclass
class OneGOneRGroup:
    group_id: str
    canonical_title: str
    system: str
    files: List[RomFile]
    recommended_keep: str
    prune_paths: List[str]

    def to_dict(self) -> Dict[str, Any]:
        return {
            'group_id': self.group_id,
            'canonical_title': self.canonical_title,
            'system': self.system,
            'files': [f.to_dict() for f in self.files],
            'recommended_keep': self.recommended_keep,
            'prune_paths': self.prune_paths
        }

@dataclass
class GamelistIssue:
    issue_type: str  # 'dead_entry', 'unindexed_rom', 'orphaned_media'
    path: str
    system: str
    details: str

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

@dataclass
class DecisionCluster:
    cluster_id: str
    title: str
    system: str
    reasons: List[str] = field(default_factory=list)  # 'duplicate', '1g1r', 'serial_match', 'mislabeled'
    reason_details: str = ""
    files: List[RomFile] = field(default_factory=list)
    selected_keep_path: Optional[str] = None
    is_ignored: bool = False
    file_actions: Dict[str, str] = field(default_factory=dict)  # path -> 'keep' | 'quarantine' | 'delete' | 'ignore'
    wasted_bytes: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return {
            'cluster_id': self.cluster_id,
            'title': self.title,
            'system': self.system,
            'reasons': self.reasons,
            'reason_details': self.reason_details,
            'files': [f.to_dict() for f in self.files],
            'selected_keep_path': self.selected_keep_path,
            'is_ignored': self.is_ignored,
            'file_actions': self.file_actions,
            'wasted_bytes': self.wasted_bytes,
            'wasted_mb': round(self.wasted_bytes / (1024 * 1024), 2)
        }

@dataclass
class ActionItem:
    source_path: str
    target_path: Optional[str]
    action: str  # 'quarantine', 'delete', 'copy', 'keep'
    reason: str
    size_bytes: int
    filename: str
    official_name: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

@dataclass
class ActionPlan:
    total_scanned: int = 0
    total_duplicates_found: int = 0
    total_pruned_1g1r: int = 0
    total_verified_dats: int = 0
    total_mislabeled: int = 0
    total_space_saved_bytes: int = 0
    total_space_saved_mb: float = 0.0
    items: List[ActionItem] = field(default_factory=list)
    duplicate_groups: List[DuplicateGroup] = field(default_factory=list)
    oneg_groups: List[OneGOneRGroup] = field(default_factory=list)
    clusters: List[DecisionCluster] = field(default_factory=list)
    gamelist_issues: List[GamelistIssue] = field(default_factory=list)
    mislabeled_items: List[Dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            'total_scanned': self.total_scanned,
            'total_duplicates_found': self.total_duplicates_found,
            'total_pruned_1g1r': self.total_pruned_1g1r,
            'total_verified_dats': self.total_verified_dats,
            'total_mislabeled': self.total_mislabeled,
            'total_space_saved_bytes': self.total_space_saved_bytes,
            'total_space_saved_mb': round(self.total_space_saved_bytes / (1024 * 1024), 2),
            'total_space_saved_gb': round(self.total_space_saved_bytes / (1024 ** 3), 2),
            'items': [item.to_dict() for item in self.items],
            'duplicate_groups': [g.to_dict() for g in self.duplicate_groups],
            'oneg_groups': [g.to_dict() for g in self.oneg_groups],
            'clusters': [c.to_dict() for c in self.clusters],
            'gamelist_issues': [i.to_dict() for i in self.gamelist_issues],
            'mislabeled_items': self.mislabeled_items
        }

@dataclass
class PipelineConfig:
    source_path: str
    target_path: Optional[str] = None
    quarantine_path: Optional[str] = None
    selected_systems: List[str] = field(default_factory=list)
    search_depth: int = 0  # 0 for unlimited / recursive
    
    # Deduplication options
    run_dedup: bool = True
    dedup_strategy: str = "both"  # "hash", "title", "both", "serial", "gamelist"
    hash_algorithm: str = "fast_md5"  # "fast_md5", "full_md5", "sha256"
    inspect_archives: bool = True
    match_by_serial: bool = True
    match_by_gamelist: bool = True
    
    # Database Verification options
    run_database_audit: bool = True
    custom_dat_dir: Optional[str] = None

    # 1G1R options
    run_1g1r: bool = True
    region_priority: List[str] = field(default_factory=lambda: ["USA", "World", "Europe", "Japan"])
    prioritize_revisions: bool = True
    exclude_betas: bool = True
    exclude_prototypes: bool = True
    exclude_unlicensed: bool = False
    exclude_demos: bool = True
    
    # Gamelist sync options
    run_gamelist_audit: bool = True
    
    # Execution mode
    action_mode: str = "quarantine"  # "quarantine", "copy", "delete", "dry_run"

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)
