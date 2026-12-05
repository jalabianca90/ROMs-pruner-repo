import os
import tempfile
import unittest

from core.comparator import DirectoryComparator


class TestDirectoryComparator(unittest.TestCase):
    def test_compare_merge_and_unwanted(self):
        with tempfile.TemporaryDirectory() as tmp:
            dir_a = os.path.join(tmp, "laptop")
            dir_b = os.path.join(tmp, "sdcard")
            os.makedirs(os.path.join(dir_a, "snes"))
            os.makedirs(os.path.join(dir_b, "sfc"))

            # Identical ROM (system mapped sfc -> snes)
            for p in [
                os.path.join(dir_a, "snes", "Super Mario World (USA).sfc"),
                os.path.join(dir_b, "sfc", "Super Mario World (USA).sfc"),
            ]:
                with open(p, "wb") as f:
                    f.write(b"123456")

            # Unwanted ROM in A
            with open(os.path.join(dir_a, "snes", "Cool Game (Beta).sfc"), "wb") as f:
                f.write(b"beta")

            # Unique ROM in B
            with open(os.path.join(dir_b, "sfc", "Chrono Trigger (USA).sfc"), "wb") as f:
                f.write(b"chrono")

            comp = DirectoryComparator()
            result = comp.compare(
                dir_a=dir_a,
                dir_b=dir_b,
                master="b",
                system_mapping={"sfc": "snes"},
                mode="merge",
            )

            self.assertEqual(result["summary"]["identical"], 1)
            self.assertEqual(result["summary"]["only_a"], 1)
            self.assertEqual(result["summary"]["only_b"], 1)
            self.assertEqual(result["summary"]["unwanted"], 1)

            actions = {e["key"]: e["recommended_action"] for e in result["entries"]}
            self.assertEqual(actions["super mario world"], "skip")
            self.assertEqual(actions["cool game"], "delete_a")
            self.assertEqual(actions["chrono trigger"], "copy_b_to_a")


if __name__ == "__main__":
    unittest.main()
