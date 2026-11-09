import os
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import List, Dict, Set, Optional, Tuple
from core.models import GamelistIssue

class GamelistManager:
    """
    Manages and audits EmulationStation and RetroBat gamelist.xml metadata.
    Detects dead entries, unindexed ROMs, and orphaned media.
    """

    TARGET_FILENAMES = {"gamelist.xml", "gameslist.xml"}
    MEDIA_SUBDIRS = {"images", "videos", "media", "titles", "marquees", "fanart", "boxart"}

    @classmethod
    def find_gamelist(cls, system_dir: str) -> Optional[str]:
        for candidate in cls.TARGET_FILENAMES:
            path = os.path.join(system_dir, candidate)
            if os.path.isfile(path):
                return path
        return None

    @classmethod
    def audit_system(cls, system_dir: str, system_name: str) -> List[GamelistIssue]:
        issues: List[GamelistIssue] = []
        gamelist_path = cls.find_gamelist(system_dir)
        if not gamelist_path:
            return issues

        try:
            tree = ET.parse(gamelist_path)
            root = tree.getroot()
        except Exception as e:
            issues.append(
                GamelistIssue(
                    issue_type="corrupt_xml",
                    path=gamelist_path,
                    system=system_name,
                    details=f"Could not parse XML: {e}"
                )
            )
            return issues

        referenced_rom_paths: Set[str] = set()
        referenced_media_paths: Set[str] = set()

        # Check each game entry
        for game_node in root.findall('game'):
            path_node = game_node.find('path')
            name_node = game_node.find('name')
            game_name = name_node.text if name_node is not None and name_node.text else "Unknown"

            if path_node is not None and path_node.text:
                rel_path = path_node.text.strip()
                # Resolve relative to system directory
                full_rom_path = os.path.normpath(os.path.join(system_dir, rel_path))
                referenced_rom_paths.add(os.path.abspath(full_rom_path).lower())

                if not os.path.exists(full_rom_path):
                    issues.append(
                        GamelistIssue(
                            issue_type="dead_entry",
                            path=full_rom_path,
                            system=system_name,
                            details=f"Game '{game_name}' ({os.path.basename(full_rom_path)}) listed in gamelist.xml but file is missing on disk."
                        )
                    )

            # Check media references
            for media_tag in ('image', 'video', 'marquee', 'thumbnail'):
                m_node = game_node.find(media_tag)
                if m_node is not None and m_node.text:
                    m_rel = m_node.text.strip()
                    m_full = os.path.normpath(os.path.join(system_dir, m_rel))
                    referenced_media_paths.add(os.path.abspath(m_full).lower())

        # Check for unindexed ROMs on disk
        for item in os.listdir(system_dir):
            full_item_path = os.path.join(system_dir, item)
            if os.path.isfile(full_item_path):
                ext = os.path.splitext(item)[1].lower()
                if ext not in {'.xml', '.txt', '.ini', '.db', '.bak'}:
                    if os.path.abspath(full_item_path).lower() not in referenced_rom_paths:
                        issues.append(
                            GamelistIssue(
                                issue_type="unindexed_rom",
                                path=full_item_path,
                                system=system_name,
                                details=f"ROM '{item}' exists on disk but is not indexed in gamelist.xml."
                            )
                        )

        # Check for orphaned media files
        for media_dir_name in cls.MEDIA_SUBDIRS:
            media_folder = os.path.join(system_dir, media_dir_name)
            if os.path.isdir(media_folder):
                for root_dir, _, files in os.walk(media_folder):
                    for file in files:
                        m_file_path = os.path.join(root_dir, file)
                        if os.path.abspath(m_file_path).lower() not in referenced_media_paths:
                            issues.append(
                                GamelistIssue(
                                    issue_type="orphaned_media",
                                    path=m_file_path,
                                    system=system_name,
                                    details=f"Media file '{file}' in {media_dir_name}/ is not referenced by any game."
                                )
                            )

        return issues

    @classmethod
    def clean_dead_entries(cls, gamelist_path: str) -> int:
        """
        Removes dead game entries whose files do not exist on disk.
        Creates a .bak backup before modifying. Returns number of removed entries.
        """
        try:
            tree = ET.parse(gamelist_path)
            root = tree.getroot()
            system_dir = os.path.dirname(gamelist_path)

            removed_count = 0
            for game in list(root.findall('game')):
                path_node = game.find('path')
                if path_node is not None and path_node.text:
                    full_path = os.path.normpath(os.path.join(system_dir, path_node.text.strip()))
                    if not os.path.exists(full_path):
                        root.remove(game)
                        removed_count += 1

            if removed_count > 0:
                # Backup
                backup_path = f"{gamelist_path}.bak"
                with open(gamelist_path, 'rb') as src, open(backup_path, 'wb') as dst:
                    dst.write(src.read())

                # Write cleaned XML with formatting
                tree.write(gamelist_path, encoding='utf-8', xml_declaration=True)

            return removed_count
        except Exception:
            return 0
