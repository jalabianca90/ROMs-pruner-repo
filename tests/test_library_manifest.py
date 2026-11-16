import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

from core.library_manifest import (
    MANIFEST_FORMAT,
    MANIFEST_VERSION,
    compare_library_manifest,
    discover_library_manifests,
    generate_library_manifest,
    reconcile_library_manifest,
    update_library_manifest,
)


class TestLibraryManifest(unittest.TestCase):

    def test_manifest_uses_scanner_records_and_relative_paths(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir) / "roms"
            system_dir = root / "nes"
            system_dir.mkdir(parents=True)
            (system_dir / "game.nes").write_bytes(b"NES data")
            (system_dir / "readme.txt").write_text("not a ROM", encoding="utf-8")
            archive_path = system_dir / "archive.zip"
            inner_name = "Included Game (USA).nes"
            with zipfile.ZipFile(archive_path, "w") as archive:
                archive.writestr(inner_name, b"Archived ROM data")

            output_path = root / "rom-library-manifest.json"
            manifest = generate_library_manifest(str(root), str(output_path))

            self.assertEqual(manifest["format"], MANIFEST_FORMAT)
            self.assertEqual(manifest["version"], MANIFEST_VERSION)
            self.assertEqual(manifest["library"]["name"], "roms")
            self.assertEqual(
                [record["path"] for record in manifest["files"]],
                ["nes/archive.zip", "nes/game.nes"]
            )

            archive_record = manifest["files"][0]
            self.assertEqual(archive_record["inner_filename"], inner_name)
            self.assertIsNotNone(archive_record["crc"])
            self.assertTrue(archive_record["crc"])
            self.assertTrue(manifest["generated_at"].endswith("+00:00"))

            saved_manifest = json.loads(output_path.read_text(encoding="utf-8"))
            self.assertEqual(saved_manifest, manifest)

    def test_output_is_excluded_even_when_named_like_a_rom(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            (root / "game.nes").write_bytes(b"NES data")
            output_path = root / "inventory.nes"
            output_path.write_text("old manifest", encoding="utf-8")

            manifest = generate_library_manifest(str(root), str(output_path))

            self.assertEqual(
                [record["path"] for record in manifest["files"]],
                ["game.nes"]
            )
            self.assertTrue(json.loads(output_path.read_text(encoding="utf-8"))["files"])
            self.assertFalse(any(name.endswith(".tmp") for name in os.listdir(root)))

    def test_rejects_non_directory_library_root(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            file_path = Path(temp_dir) / "not-a-library"
            file_path.write_text("file", encoding="utf-8")

            with self.assertRaises(NotADirectoryError):
                generate_library_manifest(str(file_path), str(Path(temp_dir) / "manifest.json"))

    def test_compare_reports_added_missing_changed_and_unchanged_without_writing(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir) / "roms"
            root.mkdir()
            (root / "same.nes").write_bytes(b"same")
            (root / "changed.nes").write_bytes(b"old")
            (root / "missing.nes").write_bytes(b"missing")
            baseline_path = Path(temp_dir) / "baseline.json"
            baseline = generate_library_manifest(str(root), str(baseline_path))
            baseline_text = baseline_path.read_text(encoding="utf-8")

            (root / "changed.nes").write_bytes(b"new")
            (root / "missing.nes").unlink()
            (root / "added.nes").write_bytes(b"added")

            report = compare_library_manifest(str(root), str(baseline_path))

            self.assertEqual(
                report["counts"],
                {"added": 1, "missing": 1, "changed": 1, "unchanged": 1}
            )
            self.assertEqual([item["path"] for item in report["added"]], ["added.nes"])
            self.assertEqual([item["path"] for item in report["missing"]], ["missing.nes"])
            self.assertEqual([item["path"] for item in report["changed"]], ["changed.nes"])
            self.assertIn("CRC changed", report["changed"][0]["reasons"])
            self.assertEqual([item["path"] for item in report["unchanged"]], ["same.nes"])
            self.assertEqual(baseline_path.read_text(encoding="utf-8"), baseline_text)
            self.assertFalse((root / "rom-library-manifest.json").exists())

    def test_compare_classifies_size_change_when_crc_is_unavailable(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir) / "roms"
            root.mkdir()
            game_path = root / "large.nes"
            game_path.write_bytes(b"first")
            baseline_path = Path(temp_dir) / "baseline.json"
            generate_library_manifest(str(root), str(baseline_path))

            (root / "large.nes").write_bytes(b"second content")
            baseline = json.loads(baseline_path.read_text(encoding="utf-8"))
            baseline["files"][0]["crc"] = None
            baseline_path.write_text(json.dumps(baseline), encoding="utf-8")

            report = compare_library_manifest(str(root), str(baseline_path))

            self.assertEqual(report["counts"]["changed"], 1)
            self.assertEqual(report["changed"][0]["reasons"], ["size changed"])

    def test_compare_excludes_the_baseline_file_when_inside_library(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir) / "roms"
            root.mkdir()
            (root / "game.nes").write_bytes(b"game")
            baseline_path = root / "baseline.nes"
            generate_library_manifest(str(root), str(baseline_path))

            report = compare_library_manifest(str(root), str(baseline_path))

            self.assertEqual(
                report["counts"],
                {"added": 0, "missing": 0, "changed": 0, "unchanged": 1}
            )

    def test_scan_progress_callback_is_forwarded_for_inventory_and_comparison(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir) / "roms"
            root.mkdir()
            (root / "game.nes").write_bytes(b"game")
            baseline_path = Path(temp_dir) / "baseline.json"
            generate_library_manifest(str(root), str(baseline_path))

            messages = []
            report = compare_library_manifest(
                str(root),
                str(baseline_path),
                progress_cb=lambda count, message: messages.append((count, message))
            )

            self.assertEqual(report["counts"]["unchanged"], 1)
            self.assertEqual(messages[-1], (1, "Scan complete"))

    def test_update_backups_baseline_and_logs_missing_and_returned_roms(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir) / "roms"
            root.mkdir()
            missing_path = root / "missing.nes"
            missing_path.write_bytes(b"missing game")
            (root / "present.nes").write_bytes(b"present game")
            manifest_path = Path(temp_dir) / "library.json"
            generate_library_manifest(str(root), str(manifest_path))
            original_manifest = manifest_path.read_bytes()

            missing_path.unlink()
            report, current = reconcile_library_manifest(str(root), str(manifest_path))
            first_update = update_library_manifest(
                str(root), str(manifest_path), report, current
            )

            self.assertEqual(Path(first_update["backup_path"]).read_bytes(), original_manifest)
            self.assertEqual(first_update["history_events_added"], 1)
            missing_event = json.loads(
                Path(first_update["missing_history_path"]).read_text(encoding="utf-8").splitlines()[0]
            )
            self.assertEqual(missing_event["event"], "missing")
            self.assertEqual(missing_event["path"], "missing.nes")
            self.assertEqual(missing_event["record"]["size_bytes"], len(b"missing game"))
            self.assertTrue(missing_event["observed_at"].endswith("+00:00"))
            self.assertEqual(
                [record["path"] for record in json.loads(
                    manifest_path.read_text(encoding="utf-8")
                )["files"]],
                ["present.nes"]
            )

            report, current = reconcile_library_manifest(str(root), str(manifest_path))
            second_update = update_library_manifest(
                str(root), str(manifest_path), report, current
            )
            self.assertEqual(second_update["history_events_added"], 0)
            self.assertEqual(
                len(Path(first_update["missing_history_path"]).read_text(encoding="utf-8").splitlines()),
                1
            )

            missing_path.write_bytes(b"missing game")
            report, current = reconcile_library_manifest(str(root), str(manifest_path))
            return_update = update_library_manifest(
                str(root), str(manifest_path), report, current
            )
            self.assertEqual(return_update["history_events_added"], 1)
            history = [
                json.loads(line)
                for line in Path(return_update["missing_history_path"])
                .read_text(encoding="utf-8")
                .splitlines()
            ]
            self.assertEqual([event["event"] for event in history], ["missing", "returned"])
            self.assertEqual(history[1]["missing_observed_at"], history[0]["observed_at"])
            self.assertTrue(history[1]["observed_at"].endswith("+00:00"))

    def test_update_rejects_baseline_modified_after_reconciliation(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir) / "roms"
            root.mkdir()
            (root / "game.nes").write_bytes(b"game")
            manifest_path = Path(temp_dir) / "library.json"
            generate_library_manifest(str(root), str(manifest_path))
            report, current = reconcile_library_manifest(str(root), str(manifest_path))

            manifest_path.write_text("{}\n", encoding="utf-8")
            with self.assertRaisesRegex(RuntimeError, "changed after comparison"):
                update_library_manifest(str(root), str(manifest_path), report, current)

    def test_compare_rejects_unsupported_or_unsafe_manifests(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir) / "roms"
            root.mkdir()
            manifest_path = Path(temp_dir) / "manifest.json"
            manifest_path.write_text(json.dumps({
                "format": MANIFEST_FORMAT,
                "version": MANIFEST_VERSION,
                "files": [{
                    "path": "../outside.nes",
                    "size_bytes": 1,
                    "crc": None,
                }],
            }), encoding="utf-8")

            with self.assertRaisesRegex(ValueError, "unsafe path"):
                compare_library_manifest(str(root), str(manifest_path))

    def test_discovery_finds_app_manifests_and_lists_unknown_candidates(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            library = Path(temp_dir) / "roms"
            library.mkdir()
            (library / "game.nes").write_bytes(b"game")
            manifests = Path(temp_dir) / "manifests"
            nested = manifests / "archive"
            nested.mkdir(parents=True)

            app_manifest_path = nested / "backup.json"
            generate_library_manifest(str(library), str(app_manifest_path))
            shutil.copyfile(app_manifest_path, nested / "backup.json.bak")
            unknown_path = nested / "old-rom-manifest.csv"
            unknown_path.write_text("filename,size\nold.nes,123\n", encoding="utf-8")
            history_path = nested / "old.missing-history.jsonl"
            history_path.write_text('{"event":"missing"}\n', encoding="utf-8")

            result = discover_library_manifests(
                str(library),
                [str(manifests), str(nested)]
            )

            recognized_by_path = {
                Path(item["path"]).name: item
                for item in result["recognized"]
            }
            self.assertEqual(set(recognized_by_path), {"backup.json", "backup.json.bak"})
            self.assertTrue(recognized_by_path["backup.json"]["compatible"])
            self.assertFalse(recognized_by_path["backup.json"]["is_backup"])
            self.assertTrue(recognized_by_path["backup.json.bak"]["is_backup"])
            self.assertEqual(
                [Path(item["path"]).name for item in result["candidates"]],
                ["old-rom-manifest.csv"]
            )
            self.assertEqual(len(result["searched_roots"]), 2)
            self.assertEqual(result["warnings"], [])

    def test_discovery_marks_unsupported_app_manifest_version(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            future_manifest = root / "future.json"
            future_manifest.write_text(json.dumps({
                "format": MANIFEST_FORMAT,
                "version": MANIFEST_VERSION + 1,
                "files": [],
            }), encoding="utf-8")

            result = discover_library_manifests(str(root))

            self.assertEqual(len(result["recognized"]), 1)
            self.assertFalse(result["recognized"][0]["compatible"])

    def test_discovery_identifies_retrobat_gamelists_separately(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir) / "roms"
            system_dir = root / "gb"
            system_dir.mkdir(parents=True)
            (system_dir / "game.gb").write_bytes(b"game")
            (system_dir / "gamelist.xml").write_text(
                "<gameList><game><path>./game.gb</path></game></gameList>",
                encoding="utf-8"
            )
            (system_dir / "gameslist.xml").write_text(
                "<gameList><game><path>./game.gb</path></game></gameList>",
                encoding="utf-8"
            )

            result = discover_library_manifests(str(root))

            self.assertEqual(
                {item["filename"] for item in result["gamelists"]},
                {"gamelist.xml", "gameslist.xml"}
            )
            self.assertEqual(result["candidates"], [])

    def test_reconciliation_cross_checks_gamelist_entries_with_rom_inventory(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir) / "roms"
            system_dir = root / "gb"
            system_dir.mkdir(parents=True)
            (system_dir / "listed.gb").write_bytes(b"listed")
            (system_dir / "unlisted.gb").write_bytes(b"unlisted")
            (system_dir / "notes.txt").write_text("not indexed as a ROM", encoding="utf-8")
            (system_dir / "gamelist.xml").write_text(
                """<gameList>
                  <game><path>./listed.gb</path><name>Listed Game</name></game>
                  <game><path>./gone.gb</path><name>Missing Game</name></game>
                  <game><path>./notes.txt</path><name>Unindexed Item</name></game>
                  <game><path>../../../outside.gb</path><name>Unsafe Entry</name></game>
                </gameList>""",
                encoding="utf-8"
            )
            baseline_path = Path(temp_dir) / "baseline.json"
            generate_library_manifest(str(root), str(baseline_path))

            report = compare_library_manifest(str(root), str(baseline_path))

            gamelist_report = report["gamelists"]
            self.assertEqual(gamelist_report["count"], 1)
            self.assertEqual(
                gamelist_report["counts"],
                {
                    "listed_present": 1,
                    "listed_missing": 1,
                    "listed_unindexed": 1,
                    "unlisted_roms": 1,
                    "invalid_paths": 1,
                    "parse_errors": 0,
                    "duplicate_path_groups": 0,
                    "duplicate_path_entries": 0,
                    "possible_duplicate_title_groups": 0,
                    "possible_duplicate_title_entries": 0,
                    "possible_duplicate_title_extras": 0,
                }
            )
            entries = gamelist_report["reports"][0]
            self.assertEqual(entries["listed_present"][0]["name"], "Listed Game")
            self.assertEqual(entries["listed_missing"][0]["path"], "gb/gone.gb")
            self.assertEqual(entries["listed_unindexed"][0]["path"], "gb/notes.txt")
            self.assertEqual(entries["unlisted_roms"][0]["path"], "gb/unlisted.gb")
            self.assertEqual(entries["invalid_paths"][0]["name"], "Unsafe Entry")
            self.assertIsNone(entries.get("parse_error"))

    def test_reconciliation_reports_corrupt_gamelist_without_failing_rom_scan(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir) / "roms"
            system_dir = root / "gb"
            system_dir.mkdir(parents=True)
            (system_dir / "game.gb").write_bytes(b"game")
            (system_dir / "gamelist.xml").write_text("<gameList>", encoding="utf-8")
            baseline_path = Path(temp_dir) / "baseline.json"
            generate_library_manifest(str(root), str(baseline_path))

            report = compare_library_manifest(str(root), str(baseline_path))

            self.assertEqual(report["counts"]["unchanged"], 1)
            self.assertEqual(report["gamelists"]["count"], 1)
            self.assertIn("parse error", report["gamelists"]["reports"][0]["parse_error"].lower())
            self.assertEqual(len(report["gamelists"]["warnings"]), 1)

    def test_gamelist_analysis_detects_duplicate_paths_and_normalized_titles(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir) / "roms"
            system_dir = root / "dreamcast"
            system_dir.mkdir(parents=True)
            (system_dir / "crazy-taxi.cdi").write_bytes(b"taxi")
            (system_dir / "crazy_taxi.cdi").write_bytes(b"taxi alt")
            (system_dir / "sonic-adventure-2.cdi").write_bytes(b"sonic")
            (system_dir / "gamelist.xml").write_text(
                """<gameList>
                  <game><path>./crazy-taxi.cdi</path><name>Crazy Taxi!</name>
                    <scrap name="Initial Scrape" /></game>
                  <game><path>crazy-taxi.cdi</path><name>Crazy Taxi -</name>
                    <scrap name="TheGamesDB" /></game>
                  <game><path>./crazy_taxi.cdi</path><name>crazy taxi</name></game>
                  <game><path>./sonic-adventure-2.cdi</path><name>Sonic Adventure 2</name></game>
                </gameList>""",
                encoding="utf-8"
            )
            baseline_path = Path(temp_dir) / "baseline.json"
            generate_library_manifest(str(root), str(baseline_path))

            report = compare_library_manifest(str(root), str(baseline_path))
            gamelist = report["gamelists"]["reports"][0]

            self.assertEqual(gamelist["counts"]["duplicate_path_groups"], 1)
            self.assertEqual(gamelist["counts"]["duplicate_path_entries"], 1)
            self.assertEqual(gamelist["counts"]["possible_duplicate_title_groups"], 1)
            self.assertEqual(gamelist["counts"]["possible_duplicate_title_entries"], 3)
            self.assertEqual(gamelist["duplicate_paths"][0]["entry_count"], 2)
            self.assertEqual(
                {entry["name"] for entry in gamelist["duplicate_paths"][0]["entries"]},
                {"Crazy Taxi!", "Crazy Taxi -"}
            )
            self.assertEqual(
                {source for entry in gamelist["duplicate_paths"][0]["entries"] for source in entry["sources"]},
                {"Initial Scrape", "TheGamesDB"}
            )
            self.assertEqual(gamelist["possible_duplicate_titles"][0]["entry_count"], 3)

    def test_gamelist_duplicate_analysis_does_not_merge_distinct_titles(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir) / "roms"
            system_dir = root / "dreamcast"
            system_dir.mkdir(parents=True)
            for filename in ("game-one.cdi", "game-two.cdi"):
                (system_dir / filename).write_bytes(filename.encode("utf-8"))
            (system_dir / "gamelist.xml").write_text(
                "<gameList>"
                "<game><path>./game-one.cdi</path><name>Game One</name></game>"
                "<game><path>./game-two.cdi</path><name>Game Two</name></game>"
                "</gameList>",
                encoding="utf-8"
            )
            baseline_path = Path(temp_dir) / "baseline.json"
            generate_library_manifest(str(root), str(baseline_path))

            report = compare_library_manifest(str(root), str(baseline_path))
            counts = report["gamelists"]["reports"][0]["counts"]

            self.assertEqual(counts["duplicate_path_groups"], 0)
            self.assertEqual(counts["possible_duplicate_title_groups"], 0)

    def test_gamelist_duplicate_titles_match_release_tagged_paths_and_case_variants(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir) / "roms"
            system_dir = root / "dreamcast"
            system_dir.mkdir(parents=True)
            rom_paths = (
                "Legacy of Kain - Soul Reaver.cdi",
                "Legacy of Kain - Soul Reaver (USA)[RDC].cdi",
                "legacy_of_kain-soul_reaver (Europe).chd",
            )
            for filename in rom_paths:
                (system_dir / filename).write_bytes(filename.encode("utf-8"))
            (system_dir / "gamelist.xml").write_text(
                """<gameList>
                  <game><path>./Legacy of Kain - Soul Reaver.cdi</path>
                    <name>Legacy of Kain - Soul Reaver</name></game>
                  <game><path>./Legacy of Kain - Soul Reaver (USA)[RDC].cdi</path>
                    <name>LEGACY OF KAIN - SOUL REAVER</name></game>
                  <game><path>./legacy_of_kain-soul_reaver (Europe).chd</path>
                    <name>Legacy of Kain: Soul Reaver</name></game>
                </gameList>""",
                encoding="utf-8"
            )
            baseline_path = Path(temp_dir) / "baseline.json"
            generate_library_manifest(str(root), str(baseline_path))

            report = compare_library_manifest(str(root), str(baseline_path))
            gamelist = report["gamelists"]["reports"][0]

            self.assertEqual(gamelist["counts"]["possible_duplicate_title_groups"], 1)
            self.assertEqual(gamelist["counts"]["possible_duplicate_title_entries"], 3)
            self.assertEqual(gamelist["counts"]["possible_duplicate_title_extras"], 2)
            self.assertEqual(
                {entry["path"] for entry in gamelist["possible_duplicate_titles"][0]["entries"]},
                {f"dreamcast/{filename}" for filename in rom_paths}
            )

    def test_compare_cli_summarizes_gamelists_without_listing_game_entries(self):
        project_root = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir) / "roms"
            system_dir = root / "nes"
            system_dir.mkdir(parents=True)
            (system_dir / "visible-game.nes").write_bytes(b"game")
            (system_dir / "gamelist.xml").write_text(
                "<gameList>"
                "<game><path>./visible-game.nes</path><name>Visible Title</name></game>"
                "<game><path>./missing-game.nes</path><name>Missing Title</name></game>"
                "</gameList>",
                encoding="utf-8"
            )
            baseline_path = Path(temp_dir) / "baseline.json"
            subprocess.run(
                [
                    sys.executable,
                    str(project_root / "rom_cli.py"),
                    "inventory",
                    str(root),
                    "--output",
                    str(baseline_path),
                ],
                check=True,
                cwd=project_root,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            result = subprocess.run(
                [
                    sys.executable,
                    str(project_root / "rom_cli.py"),
                    "inventory",
                    str(root),
                    "--compare",
                    str(baseline_path),
                ],
                check=True,
                cwd=project_root,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
            )
            output = " ".join(result.stdout.split())

            self.assertIn("Frontend Gamelist Cross-Check", output)
            self.assertIn("nes/gamelist.xml", output)
            self.assertIn("Discrepancies", output)
            self.assertIn("Missing", output)
            self.assertIn("duplicate paths=0", output)
            self.assertIn("possible duplicate entries=0 in 0 groups (0 extra)", output)
            self.assertNotIn("Visible Title", output)
            self.assertNotIn("Missing Title", output)
            self.assertNotIn("missing-game.nes", output)


if __name__ == "__main__":
    unittest.main()
