import os
import tempfile
import unittest

from core.scan_cache import ScanCache
from core.scanner import RomScanner


class TestScanCache(unittest.TestCase):
    def test_incremental_cache_and_quarantine_exclusion(self):
        with tempfile.TemporaryDirectory() as tmp:
            rom_root = os.path.join(tmp, "roms")
            cache_dir = os.path.join(tmp, "cache")
            os.makedirs(os.path.join(rom_root, "snes"))
            os.makedirs(os.path.join(rom_root, "_Quarantine"))

            rom_path = os.path.join(rom_root, "snes", "Super Mario World (USA).sfc")
            with open(rom_path, "wb") as f:
                f.write(b"123456")

            # Should be ignored by scanner
            with open(os.path.join(rom_root, "_Quarantine", "Reject (Beta).sfc"), "wb") as f:
                f.write(b"reject")

            cache = ScanCache(cache_dir=cache_dir)
            scanner = RomScanner(inspect_archives=False)

            first = scanner.scan_directory(rom_root, compute_crc=False, use_cache=True, cache=cache)
            self.assertEqual(len(first), 1)
            self.assertEqual(first[0].filename, "Super Mario World (USA).sfc")

            # Second scan should hit cache
            second = scanner.scan_directory(rom_root, compute_crc=False, use_cache=True, cache=cache)
            self.assertEqual(len(second), 1)
            self.assertEqual(second[0].size_bytes, 6)

            # Modify file -> cache miss and updated size
            with open(rom_path, "wb") as f:
                f.write(b"1234567890")
            third = scanner.scan_directory(rom_root, compute_crc=False, use_cache=True, cache=cache)
            self.assertEqual(len(third), 1)
            self.assertEqual(third[0].size_bytes, 10)


if __name__ == "__main__":
    unittest.main()
