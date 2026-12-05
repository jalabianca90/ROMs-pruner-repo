import os
import tempfile
import unittest

from core.transfer_executor import TransferExecutor


class TestTransferExecutor(unittest.TestCase):
    def test_copy_move_replace_delete_with_quarantine(self):
        with tempfile.TemporaryDirectory() as tmp:
            dir_a = os.path.join(tmp, "laptop")
            dir_b = os.path.join(tmp, "sdcard")
            os.makedirs(os.path.join(dir_a, "snes"))
            os.makedirs(os.path.join(dir_b, "snes"))

            copy_src = os.path.join(dir_a, "snes", "GameCopy.sfc")
            move_src = os.path.join(dir_a, "snes", "GameMove.sfc")
            del_src = os.path.join(dir_a, "snes", "GameBeta.sfc")
            rep_a = os.path.join(dir_a, "snes", "GameRep.sfc")
            rep_b = os.path.join(dir_b, "snes", "GameRep.sfc")

            with open(copy_src, "wb") as f:
                f.write(b"copydata")
            with open(move_src, "wb") as f:
                f.write(b"movedata12")
            with open(del_src, "wb") as f:
                f.write(b"beta")
            with open(rep_a, "wb") as f:
                f.write(b"newversion!!")
            with open(rep_b, "wb") as f:
                f.write(b"old")

            items = [
                {
                    "id": "1",
                    "system": "snes",
                    "action": "copy_a_to_b",
                    "rom_a": {"path": copy_src, "filename": "GameCopy.sfc", "size_bytes": 8},
                    "rom_b": None,
                },
                {
                    "id": "2",
                    "system": "snes",
                    "action": "move_a_to_b",
                    "rom_a": {"path": move_src, "filename": "GameMove.sfc", "size_bytes": 10},
                    "rom_b": None,
                },
                {
                    "id": "3",
                    "system": "snes",
                    "action": "delete_a",
                    "rom_a": {"path": del_src, "filename": "GameBeta.sfc", "size_bytes": 4},
                    "rom_b": None,
                },
                {
                    "id": "4",
                    "system": "snes",
                    "action": "replace_b_with_a",
                    "rom_a": {"path": rep_a, "filename": "GameRep.sfc", "size_bytes": 12},
                    "rom_b": {"path": rep_b, "filename": "GameRep.sfc", "size_bytes": 3},
                },
            ]

            res = TransferExecutor.execute(dir_a, dir_b, items, delete_mode="quarantine")
            self.assertEqual(res["copied"], 1)
            self.assertEqual(res["moved"], 1)
            self.assertEqual(res["deleted"], 1)
            self.assertEqual(res["replaced"], 1)
            self.assertEqual(res["failed"], 0)
            self.assertEqual(res["bytes_freed_a"], 14)  # 10 moved + 4 deleted
            self.assertEqual(res["bytes_freed_b"], 3)   # old replaced file

            # Verify destination files exist with expected content
            self.assertTrue(os.path.isfile(os.path.join(dir_b, "snes", "GameCopy.sfc")))
            self.assertTrue(os.path.isfile(os.path.join(dir_b, "snes", "GameMove.sfc")))
            self.assertFalse(os.path.exists(move_src))
            self.assertFalse(os.path.exists(del_src))
            with open(rep_b, "rb") as f:
                self.assertEqual(f.read(), b"newversion!!")

            # Verify quarantine files exist
            self.assertTrue(os.path.isfile(os.path.join(dir_a, "_Quarantine", "snes", "GameMove.sfc")))
            self.assertTrue(os.path.isfile(os.path.join(dir_a, "_Quarantine", "snes", "GameBeta.sfc")))
            self.assertTrue(os.path.isfile(os.path.join(dir_b, "_Quarantine", "snes", "GameRep.sfc")))


if __name__ == "__main__":
    unittest.main()
