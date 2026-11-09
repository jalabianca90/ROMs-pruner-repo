import os
import zipfile
from typing import Optional, Dict

class HeaderInspector:
    """
    Inspects internal console cartridge headers (GBA, NDS, SNES, Genesis, etc.)
    directly from raw ROM files or inside ZIP archives.
    """

    @classmethod
    def read_header_bytes(cls, file_path: str, max_bytes: int = 512) -> Optional[bytes]:
        ext = os.path.splitext(file_path)[1].lower()
        try:
            if ext == '.zip':
                with zipfile.ZipFile(file_path, 'r') as z:
                    names = [n for n in z.namelist() if not z.getinfo(n).is_dir()]
                    if not names:
                        return None
                    with z.open(names[0]) as f:
                        return f.read(max_bytes)
            else:
                with open(file_path, 'rb') as f:
                    return f.read(max_bytes)
        except Exception:
            return None

    @classmethod
    def inspect_gba(cls, header_bytes: bytes) -> Optional[Dict[str, str]]:
        """
        GBA Header:
        - 0xA0 to 0xAB (12 bytes): Game Title
        - 0xAC to 0xAF (4 bytes): Game Code (e.g. BQZE: B=GBA, QZ=Title ID, E=Region USA)
        - 0xB0 to 0xB1 (2 bytes): Maker Code
        """
        if len(header_bytes) < 0xB2:
            return None

        try:
            raw_title = header_bytes[0xA0:0xAC].decode('latin1', errors='ignore').strip('\x00').strip()
            raw_code = header_bytes[0xAC:0xB0].decode('latin1', errors='ignore').strip('\x00').strip()
            raw_maker = header_bytes[0xB0:0xB2].decode('latin1', errors='ignore').strip('\x00').strip()

            if not raw_code or len(raw_code) < 3 or not raw_code.isalnum():
                return None

            # Base code is first 3 characters (e.g. 'BQZ' for Avatar, 'BWE' for Burning Earth, 'AXV' for Pokemon Ruby)
            # 4th character is region code: E=USA, P=Europe, J=Japan, D=German, F=French, I=Italian, S=Spanish
            base_code = raw_code[:3]
            region_code = raw_code[3:] if len(raw_code) >= 4 else ""

            return {
                "system": "gba",
                "internal_title": raw_title,
                "game_code": raw_code,
                "base_game_id": base_code,
                "header_region_code": region_code,
                "maker_code": raw_maker
            }
        except Exception:
            return None

    @classmethod
    def inspect_nds(cls, header_bytes: bytes) -> Optional[Dict[str, str]]:
        """
        Nintendo DS Header:
        - 0x00 to 0x0B (12 bytes): Game Title
        - 0x0C to 0x0F (4 bytes): Game Code (e.g. NTR-XXXX)
        """
        if len(header_bytes) < 0x14:
            return None
        try:
            raw_title = header_bytes[0x00:0x0C].decode('latin1', errors='ignore').strip('\x00').strip()
            raw_code = header_bytes[0x0C:0x10].decode('latin1', errors='ignore').strip('\x00').strip()
            if not raw_code or len(raw_code) < 3:
                return None

            base_code = raw_code[:3]
            return {
                "system": "nds",
                "internal_title": raw_title,
                "game_code": raw_code,
                "base_game_id": base_code
            }
        except Exception:
            return None

    @classmethod
    def inspect_rom(cls, file_path: str, system: Optional[str] = None) -> Optional[Dict[str, str]]:
        header = cls.read_header_bytes(file_path, 512)
        if not header:
            return None

        sys_lower = (system or "").lower()
        if sys_lower in ("gba", "gameboy advance") or file_path.lower().endswith(".gba"):
            return cls.inspect_gba(header)
        elif sys_lower in ("nds", "nintendo ds") or file_path.lower().endswith(".nds"):
            return cls.inspect_nds(header)

        # Only fallback if system is completely unknown
        if not system or sys_lower == "unknown":
            gba_res = cls.inspect_gba(header)
            if gba_res:
                return gba_res

        return None
