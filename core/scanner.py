import os
import zipfile
import zlib
from pathlib import Path
from typing import Dict, List, Set, Optional, Callable, Any, Tuple
from collections import Counter

from core.models import RomFile
from core.rom_parser import RomParser
from core.header_inspector import HeaderInspector
from core.gamelist import GamelistManager
from core.scan_cache import ScanCache

class RomScanner:
    """
    Filesystem scanner that indexes ROMs, identifies systems,
    inspects ZIP archive payloads, reads internal cartridge headers,
    and applies filename and gamelist metadata.
    """

    IGNORED_DIRS: Set[str] = {
        "_quarantine",
        ".git",
        "__pycache__",
        "$recycle.bin",
        "system volume information",
    }

    ROM_EXTENSIONS: Set[str] = {
        '.zip', '.7z', '.rar', '.iso', '.chd', '.bin', '.cue', '.pbp', '.img', '.m3u',
        '.sfc', '.smc', '.gba', '.gb', '.gbc', '.n64', '.z64', '.v64', '.nds',
        '.nes', '.snes', '.md', '.gen', '.sms', '.gg', '.ngp', '.wsc', '.rom',
        '.gdi', '.lcd', '.vhd', '.cdi', '.rvz', '.cso', '.wbfs', '.3ds', '.cia'
    }

    NOISE_EXTENSIONS: Set[str] = {
        '.xml', '.html', '.txt', '.ini', '.json', '.log', '.url', '.lnk',
        '.jpg', '.jpeg', '.png', '.gif', '.mp4', '.avi', '.mkv', '.webm',
        '.pdf', '.dat', '.db', '.bak'
    }

    SYSTEM_EXTENSION_MAP: Dict[str, str] = {
        '.nes': 'nes',
        '.sfc': 'snes',
        '.smc': 'snes',
        '.gb': 'gb',
        '.gbc': 'gbc',
        '.gba': 'gba',
        '.n64': 'n64',
        '.z64': 'n64',
        '.v64': 'n64',
        '.nds': 'nds',
        '.3ds': '3ds',
        '.gg': 'gamegear',
        '.sms': 'mastersystem',
        '.md': 'megadrive',
        '.gen': 'genesis',
        '.pbp': 'psp',
        '.cso': 'psp',
        '.rvz': 'gamecube',
        '.wbfs': 'wii'
    }

    def __init__(self, custom_extensions: Optional[Set[str]] = None, inspect_archives: bool = True):
        if custom_extensions:
            self.allowed_extensions = {ext.lower() for ext in custom_extensions}
        else:
            self.allowed_extensions = self.ROM_EXTENSIONS
        self.inspect_archives = inspect_archives
        self._gamelist_cache: Dict[str, Dict[str, str]] = {}  # system_dir -> { abs_path_lower: scraped_name }

    def detect_system(self, file_path: str, root_dir: str, inner_name: Optional[str] = None) -> str:
        try:
            # 1. Check relative directory structure
            rel_parts = Path(file_path).relative_to(root_dir).parts
            if len(rel_parts) > 1:
                candidate = rel_parts[0]
                if candidate.lower() not in {'roms', 'rom', 'games'}:
                    return candidate

            # 2. Check if root_dir itself is named after a known system
            root_basename = Path(root_dir).name.lower()
            if root_basename in self.SYSTEM_EXTENSION_MAP.values():
                return root_basename

            # 3. Check inner filename extension if archive
            if inner_name:
                inner_ext = Path(inner_name).suffix.lower()
                if inner_ext in self.SYSTEM_EXTENSION_MAP:
                    return self.SYSTEM_EXTENSION_MAP[inner_ext]

            # 4. Check file extension
            ext = Path(file_path).suffix.lower()
            return self.SYSTEM_EXTENSION_MAP.get(ext, "Unknown")
        except Exception:
            return "Unknown"

    def _load_gamelist_names(self, system_dir: str) -> Dict[str, str]:
        if system_dir in self._gamelist_cache:
            return self._gamelist_cache[system_dir]

        names_map: Dict[str, str] = {}
        xml_path = GamelistManager.find_gamelist(system_dir)
        if xml_path:
            try:
                import xml.etree.ElementTree as ET
                tree = ET.parse(xml_path)
                for game in tree.getroot().findall('game'):
                    p_node = game.find('path')
                    n_node = game.find('name')
                    if p_node is not None and p_node.text and n_node is not None and n_node.text:
                        full = os.path.normpath(os.path.join(system_dir, p_node.text.strip()))
                        names_map[os.path.abspath(full).lower()] = n_node.text.strip()
            except Exception:
                pass
        self._gamelist_cache[system_dir] = names_map
        return names_map

    def inspect_archive_metadata(self, file_path: str) -> Tuple[Optional[str], Optional[str]]:
        """
        Returns (inner_filename, crc_hex) without extracting to disk.
        """
        if not self.inspect_archives or not file_path.lower().endswith('.zip'):
            return None, None

        try:
            with zipfile.ZipFile(file_path, 'r') as z:
                names = [n for n in z.namelist() if not z.getinfo(n).is_dir()]
                if names:
                    first = names[0]
                    crc_int = z.getinfo(first).CRC
                    crc_hex = hex(crc_int)[2:].lower().zfill(8)
                    return first, crc_hex
        except Exception:
            pass
        return None, None

    def scan_directory(
        self,
        root_dir: str,
        selected_systems: Optional[List[str]] = None,
        max_depth: int = 0,
        progress_cb: Optional[Callable[[int, str], None]] = None,
        cancel_event: Optional[Any] = None,
        compute_crc: bool = True,
        use_cache: bool = True,
        cache: Optional[ScanCache] = None,
    ) -> List[RomFile]:
        results: List[RomFile] = []
        target_systems = set(s.lower() for s in selected_systems) if selected_systems else None
        root_path = Path(root_dir).resolve()

        scan_cache = cache or (ScanCache() if use_cache else None)
        cached_entries = scan_cache.load(root_dir) if (use_cache and scan_cache) else {}
        new_cache: Dict[str, Dict[str, Any]] = {}
        
        count = 0
        for current_root, dirs, files in os.walk(root_dir):
            if cancel_event and cancel_event.is_set():
                break
            dirs[:] = [d for d in dirs if d.lower() not in self.IGNORED_DIRS]
            current_path = Path(current_root).resolve()
            
            if max_depth > 0:
                depth = len(current_path.relative_to(root_path).parts)
                if depth >= max_depth:
                    dirs.clear()

            # Pre-load gamelist names for current folder if applicable
            gamelist_names = self._load_gamelist_names(current_root)

            for filename in files:
                if cancel_event and cancel_event.is_set():
                    break
                ext = os.path.splitext(filename)[1].lower()
                if ext in self.NOISE_EXTENSIONS or ext not in self.allowed_extensions:
                    continue

                full_path = os.path.join(current_root, filename)

                try:
                    stat_info = os.stat(full_path)
                except (OSError, PermissionError):
                    continue

                rel_path = os.path.relpath(full_path, root_dir)

                # Incremental cache hit check (size + mtime_ns match)
                if use_cache and rel_path in cached_entries:
                    c_entry = cached_entries[rel_path]
                    if (
                        c_entry.get("size_bytes") == stat_info.st_size
                        and c_entry.get("mtime_ns") == stat_info.st_mtime_ns
                    ):
                        cached_rom = ScanCache.from_cache_entry(c_entry, full_path)
                        needs_crc = compute_crc and stat_info.st_size < 64 * 1024 * 1024
                        if cached_rom is not None and (not needs_crc or cached_rom.crc):
                            new_cache[rel_path] = c_entry
                            if not target_systems or cached_rom.system.lower() in target_systems:
                                results.append(cached_rom)
                                count += 1
                                if progress_cb and (count == 1 or count % 10 == 0):
                                    progress_cb(count, filename)
                            continue
                
                # 1. Archive Inspection (if zipped)
                inner_name, crc_hex = self.inspect_archive_metadata(full_path)

                system_name = self.detect_system(full_path, root_dir, inner_name=inner_name)

                if target_systems and system_name.lower() not in target_systems:
                    continue

                try:
                    # If not zipped, compute CRC from raw file if requested and small (<64MB)
                    if compute_crc and not crc_hex and stat_info.st_size < 64 * 1024 * 1024:
                        try:
                            with open(full_path, 'rb') as f:
                                crc_hex = hex(zlib.crc32(f.read()) & 0xffffffff)[2:].lower().zfill(8)
                        except Exception:
                            pass

                    # 2. Parse Filename (prefer inner filename if it has richer region/revision info)
                    meta_disk = RomParser.parse_filename(filename)
                    if inner_name:
                        meta_inner = RomParser.parse_filename(inner_name)
                        # If inner has regions/revisions and disk does not, use inner
                        if meta_inner['regions'] and not meta_disk['regions']:
                            parsed_meta = meta_inner
                        else:
                            parsed_meta = meta_disk
                    else:
                        parsed_meta = meta_disk

                    # 3. Cartridge Header Inspection (GBA / NDS)
                    header_info = HeaderInspector.inspect_rom(full_path, system_name)
                    game_code = header_info.get("game_code") if header_info else None
                    base_game_id = header_info.get("base_game_id") if header_info else None

                    # 4. Gamelist Name Cross-Reference
                    abs_lower = os.path.abspath(full_path).lower()
                    gamelist_name = gamelist_names.get(abs_lower)

                    rom = RomFile(
                        path=full_path,
                        filename=filename,
                        extension=ext,
                        system=system_name,
                        size_bytes=stat_info.st_size,
                        crc=crc_hex,
                        inner_filename=inner_name,
                        game_code=game_code,
                        base_game_id=base_game_id,
                        canonical_title=parsed_meta['canonical_title'],
                        regions=parsed_meta['regions'],
                        revision=parsed_meta['revision'],
                        disc=parsed_meta['disc'],
                        tags=parsed_meta['tags'],
                        in_gamelist=bool(gamelist_name),
                        gamelist_name=gamelist_name
                    )
                    results.append(rom)
                    new_cache[rel_path] = ScanCache.to_cache_entry(rom, stat_info.st_size, stat_info.st_mtime_ns)
                    count += 1

                    if progress_cb and (count == 1 or count % 10 == 0):
                        progress_cb(count, filename)
                except (OSError, PermissionError):
                    continue

        if scan_cache and new_cache:
            if cancel_event and cancel_event.is_set():
                merged = dict(cached_entries)
                merged.update(new_cache)
                scan_cache.save(root_dir, merged)
            else:
                scan_cache.save(root_dir, new_cache)

        if progress_cb:
            progress_cb(count, "Scan complete")

        return results

    def get_available_systems(self, root_dir: str) -> Dict[str, int]:
        counts = Counter()
        if not os.path.isdir(root_dir):
            return {}

        for item in os.listdir(root_dir):
            if item.lower() in self.IGNORED_DIRS:
                continue
            item_path = os.path.join(root_dir, item)
            if os.path.isdir(item_path):
                system_rom_count = 0
                for root, _, files in os.walk(item_path):
                    for f in files:
                        ext = os.path.splitext(f)[1].lower()
                        if ext in self.allowed_extensions and ext not in self.NOISE_EXTENSIONS:
                            system_rom_count += 1
                if system_rom_count > 0:
                    counts[item] = system_rom_count

        return dict(counts)
