import hashlib
import json
import os
from dataclasses import asdict
from typing import Any, Dict, Optional

from core.models import RomFile


class ScanCache:
    """
    Persistent per-directory scan cache keyed by resolved root path.
    Stores file size, mtime_ns, and serialized RomFile metadata so repeat
    scans skip unchanged files without re-reading archives, headers, or CRCs.
    """

    CACHE_VERSION = 1

    def __init__(self, cache_dir: Optional[str] = None):
        if cache_dir is None:
            project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
            cache_dir = os.path.join(project_root, ".rom_cache")
        self.cache_dir = cache_dir

    def _cache_path(self, root_dir: str) -> str:
        norm = os.path.abspath(root_dir).lower()
        digest = hashlib.sha1(norm.encode("utf-8")).hexdigest()[:16]
        return os.path.join(self.cache_dir, f"scan_{digest}.json")

    def load(self, root_dir: str) -> Dict[str, Dict[str, Any]]:
        path = self._cache_path(root_dir)
        if not os.path.isfile(path):
            return {}
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            if data.get("version") != self.CACHE_VERSION:
                return {}
            files = data.get("files", {})
            return files if isinstance(files, dict) else {}
        except (OSError, json.JSONDecodeError, ValueError):
            return {}

    def save(self, root_dir: str, entries: Dict[str, Dict[str, Any]]) -> None:
        os.makedirs(self.cache_dir, exist_ok=True)
        path = self._cache_path(root_dir)
        tmp_path = f"{path}.tmp"
        payload = {
            "version": self.CACHE_VERSION,
            "root_dir": os.path.abspath(root_dir),
            "files": entries,
        }
        try:
            with open(tmp_path, "w", encoding="utf-8") as f:
                json.dump(payload, f)
            os.replace(tmp_path, path)
        except OSError:
            if os.path.exists(tmp_path):
                try:
                    os.remove(tmp_path)
                except OSError:
                    pass

    @staticmethod
    def to_cache_entry(rom: RomFile, size_bytes: int, mtime_ns: int) -> Dict[str, Any]:
        return {
            "size_bytes": size_bytes,
            "mtime_ns": mtime_ns,
            "rom": asdict(rom),
        }

    @staticmethod
    def from_cache_entry(entry: Dict[str, Any], full_path: str) -> Optional[RomFile]:
        rom_data = entry.get("rom")
        if not isinstance(rom_data, dict):
            return None
        try:
            rom_data = dict(rom_data)
            rom_data["path"] = full_path
            return RomFile(**rom_data)
        except TypeError:
            return None
