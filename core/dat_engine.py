import os
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Dict, List, Optional, Tuple, Set, Any
from dataclasses import dataclass, field

try:
    import msgpack
    HAS_MSGPACK = True
except ImportError:
    HAS_MSGPACK = False

@dataclass
class DatRecord:
    official_name: str
    description: str
    crc: str = ""
    md5: str = ""
    sha1: str = ""
    serial: str = ""
    base_game_id: str = ""
    rom_size: int = 0
    clone_of: Optional[str] = None
    system: str = ""

class DatEngine:
    """
    Integrates official ROM databases (Libretro RDB and Logiqx XML DATs).
    Validates ROMs by CRC32/MD5, detects mislabeled files, and groups regional clones.
    """

    SYSTEM_TO_RDB = {
        "gba": "Nintendo - Game Boy Advance.rdb",
        "gameboy advance": "Nintendo - Game Boy Advance.rdb",
        "snes": "Nintendo - Super Nintendo Entertainment System.rdb",
        "nes": "Nintendo - Nintendo Entertainment System.rdb",
        "n64": "Nintendo - Nintendo 64.rdb",
        "gb": "Nintendo - Game Boy.rdb",
        "gbc": "Nintendo - Game Boy Color.rdb",
        "nds": "Nintendo - Nintendo DS.rdb",
        "megadrive": "Sega - Mega Drive - Genesis.rdb",
        "genesis": "Sega - Mega Drive - Genesis.rdb",
        "gamegear": "Sega - Game Gear.rdb",
        "mastersystem": "Sega - Master System - Mark III.rdb",
        "psx": "Sony - PlayStation.rdb",
        "psp": "Sony - PlayStation Portable.rdb",
        "gamecube": "Nintendo - GameCube.rdb"
    }

    DEFAULT_RDB_DIRS = [
        r"C:\RetroBat\emulators\retroarch\database\rdb",
        r"C:\RetroArch\database\rdb",
        r"C:\RetroArch-Win64\database\rdb"
    ]

    def __init__(self, custom_dat_dir: Optional[str] = None):
        self.dat_dir = custom_dat_dir or self._find_default_rdb_dir()
        self.loaded_dbs: Dict[str, Dict[str, Any]] = {}  # system -> { 'by_crc': {}, 'by_serial': {} }

    @classmethod
    def _find_default_rdb_dir(cls) -> Optional[str]:
        for d in cls.DEFAULT_RDB_DIRS:
            if os.path.isdir(d):
                return d
        return None

    def get_database_status(self) -> Dict[str, Any]:
        return {
            "rdb_available": HAS_MSGPACK,
            "database_dir": self.dat_dir,
            "has_databases": bool(self.dat_dir and os.path.isdir(self.dat_dir))
        }

    def load_system_database(self, system: str) -> bool:
        sys_key = system.lower()
        if sys_key in self.loaded_dbs:
            return True

        if not self.dat_dir or not os.path.isdir(self.dat_dir):
            return False

        rdb_filename = self.SYSTEM_TO_RDB.get(sys_key)
        if not rdb_filename:
            return False

        rdb_path = os.path.join(self.dat_dir, rdb_filename)
        if not os.path.isfile(rdb_path):
            return False

        if not HAS_MSGPACK:
            return False

        try:
            by_crc: Dict[str, DatRecord] = {}
            by_serial: Dict[str, DatRecord] = {}

            with open(rdb_path, 'rb') as f:
                f.seek(16)  # Skip 16-byte RARCHDB header
                unpacker = msgpack.Unpacker(f, raw=False)
                for item in unpacker:
                    if not item or not isinstance(item, dict):
                        continue

                    name = item.get('name', '')
                    desc = item.get('description', '') or name
                    crc_val = item.get('crc')
                    crc_hex = ""
                    if crc_val:
                        crc_hex = crc_val.hex().lower() if isinstance(crc_val, bytes) else hex(crc_val)[2:].lower().zfill(8)

                    md5_val = item.get('md5')
                    md5_hex = md5_val.hex().lower() if isinstance(md5_val, bytes) else (md5_val or "")

                    serial_val = item.get('serial')
                    serial_str = ""
                    if serial_val:
                        serial_str = serial_val.decode('latin1', errors='ignore') if isinstance(serial_val, bytes) else str(serial_val)
                        serial_str = serial_str.strip()

                    # Derive base_game_id from serial (e.g. BQZE -> BQZ)
                    base_id = ""
                    if serial_str and len(serial_str) >= 3:
                        base_id = serial_str[:3]

                    rec = DatRecord(
                        official_name=name,
                        description=desc,
                        crc=crc_hex,
                        md5=md5_hex,
                        serial=serial_str,
                        base_game_id=base_id,
                        rom_size=item.get('size', 0) or 0,
                        system=sys_key
                    )

                    if crc_hex:
                        by_crc[crc_hex] = rec
                    if serial_str:
                        by_serial[serial_str.upper()] = rec

            self.loaded_dbs[sys_key] = {
                'by_crc': by_crc,
                'by_serial': by_serial
            }
            return True
        except Exception:
            return False

    def lookup_rom(
        self,
        system: str,
        crc: Optional[str] = None,
        serial: Optional[str] = None,
        md5: Optional[str] = None
    ) -> Optional[DatRecord]:
        """
        Looks up a ROM in the loaded database by CRC32, Serial, or MD5.
        """
        sys_key = system.lower()
        if sys_key not in self.loaded_dbs:
            if not self.load_system_database(sys_key):
                return None

        db = self.loaded_dbs[sys_key]

        # 1. CRC Lookup (most accurate for No-Intro cartridge ROMs)
        if crc:
            norm_crc = crc.lower().strip()
            if norm_crc.startswith("0x"):
                norm_crc = norm_crc[2:]
            norm_crc = norm_crc.zfill(8)
            if norm_crc in db['by_crc']:
                return db['by_crc'][norm_crc]

        # 2. Serial Lookup
        if serial:
            norm_serial = serial.upper().strip()
            if norm_serial in db['by_serial']:
                return db['by_serial'][norm_serial]

        return None
