import os
import tempfile
import unittest
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path

from core.models import RomFile, PipelineConfig
from core.rom_parser import RomParser
from core.hasher import RomHasher
from core.scanner import RomScanner
from core.deduper import RomDeduper
from core.pruner_1g1r import OneGOneRPruner
from core.gamelist import GamelistManager
from core.header_inspector import HeaderInspector
from core.pipeline import PipelineOrchestrator

class TestRomCore(unittest.TestCase):

    def test_rom_parser_standard(self):
        filename = "Super Mario World (USA) (Rev 1).sfc"
        meta = RomParser.parse_filename(filename)
        self.assertEqual(meta["canonical_title"], "Super Mario World")
        self.assertIn("USA", meta["regions"])
        self.assertEqual(meta["revision"], "1")
        self.assertIsNone(meta["disc"])
        self.assertEqual(meta["tags"], [])

    def test_rom_parser_multi_disc_and_tags(self):
        filename = "Final Fantasy VII (USA) (Disc 1) (Beta) [!].chd"
        meta = RomParser.parse_filename(filename)
        self.assertEqual(meta["canonical_title"], "Final Fantasy VII")
        self.assertIn("USA", meta["regions"])
        self.assertEqual(meta["disc"], "Disc 1")
        self.assertIn("beta", meta["tags"])
        self.assertIn("verified", meta["tags"])

    def test_rom_parser_inverted_article(self):
        filename = "Legend of Zelda, The - A Link to the Past (USA).sfc"
        meta = RomParser.parse_filename(filename)
        self.assertEqual(meta["canonical_title"], "The Legend of Zelda - A Link to the Past")

    def test_multi_disc_preservation(self):
        config = PipelineConfig(
            source_path=".",
            region_priority=["USA"],
            prioritize_revisions=True
        )

        disc1 = RomFile(
            path="path/to/Metal Gear Solid (USA) (Disc 1).chd",
            filename="Metal Gear Solid (USA) (Disc 1).chd",
            extension=".chd",
            system="psx",
            size_bytes=500000,
            canonical_title="Metal Gear Solid",
            regions=["USA"],
            disc="Disc 1"
        )
        disc2 = RomFile(
            path="path/to/Metal Gear Solid (USA) (Disc 2).chd",
            filename="Metal Gear Solid (USA) (Disc 2).chd",
            extension=".chd",
            system="psx",
            size_bytes=500000,
            canonical_title="Metal Gear Solid",
            regions=["USA"],
            disc="Disc 2"
        )

        groups = OneGOneRPruner.process_1g1r([disc1, disc2], config)
        self.assertEqual(len(groups), 0, "Discs 1 & 2 should not be treated as duplicates of each other")

    def test_header_inspector_gba(self):
        # Create a mock 512-byte GBA header
        header = bytearray(512)
        # Title at 0xA0: 'AVATAR'
        title = b"AVATAR\x00\x00\x00\x00\x00\x00"
        header[0xA0:0xAC] = title
        # GameCode at 0xAC: 'BQZE'
        code = b"BQZE"
        header[0xAC:0xB0] = code
        # Maker at 0xB0: '78'
        header[0xB0:0xB2] = b"78"

        parsed = HeaderInspector.inspect_gba(bytes(header))
        self.assertIsNotNone(parsed)
        self.assertEqual(parsed["internal_title"], "AVATAR")
        self.assertEqual(parsed["game_code"], "BQZE")
        self.assertEqual(parsed["base_game_id"], "BQZ")
        self.assertEqual(parsed["header_region_code"], "E")

    def test_1g1r_serial_clustering(self):
        # Even with completely different localized titles, sharing base_game_id groups them!
        config = PipelineConfig(
            source_path=".",
            region_priority=["USA", "Europe"],
            match_by_serial=True
        )

        rom_usa = RomFile(
            path="path/to/Avatar - The Last Airbender.zip",
            filename="Avatar - The Last Airbender.zip",
            extension=".zip",
            system="gba",
            size_bytes=3000000,
            base_game_id="BQZ",
            regions=["USA"],
            canonical_title="Avatar - The Last Airbender"
        )

        rom_europe = RomFile(
            path="path/to/Avatar - The Legend of Aang.zip",
            filename="Avatar - The Legend of Aang.zip",
            extension=".zip",
            system="gba",
            size_bytes=3000000,
            base_game_id="BQZ",
            regions=["Europe"],
            canonical_title="Avatar - The Legend of Aang"
        )

        groups = OneGOneRPruner.process_1g1r([rom_usa, rom_europe], config)
        self.assertEqual(len(groups), 1, "Should group together via base_game_id BQZ")
        self.assertEqual(groups[0].recommended_keep, rom_usa.path)
        self.assertIn(rom_europe.path, groups[0].prune_paths)

    def test_archive_inner_inspection(self):
        with tempfile.TemporaryDirectory() as td:
            zip_path = os.path.join(td, "MyZippedGame.zip")
            inner_name = "Super Mario World (USA) (Rev 1).sfc"
            with zipfile.ZipFile(zip_path, 'w') as z:
                z.writestr(inner_name, b"SNES ROM DATA CONTENT")

            scanner = RomScanner(inspect_archives=True)
            roms = scanner.scan_directory(td)
            self.assertEqual(len(roms), 1)
            rom = roms[0]
            self.assertEqual(rom.inner_filename, inner_name)
            self.assertIn("USA", rom.regions)
            self.assertEqual(rom.revision, "1")
            self.assertIsNotNone(rom.crc)

    def test_hasher_sample_and_full(self):
        with tempfile.NamedTemporaryFile(delete=False) as tf:
            tf.write(b"ROM DATA TEST CONTENT" * 100)
            tf_path = tf.name

        try:
            sample = RomHasher.get_sample_hash(tf_path)
            full = RomHasher.get_full_hash(tf_path, algo="md5")
            self.assertTrue(sample.startswith("sample:"))
            self.assertEqual(len(full), 32)
        finally:
            os.remove(tf_path)

    def test_1g1r_scoring(self):
        config = PipelineConfig(
            source_path=".",
            region_priority=["USA", "World", "Europe", "Japan"],
            prioritize_revisions=True,
            exclude_betas=True
        )

        rom_usa_rev1 = RomFile(
            path="path/to/Mario (USA) (Rev 1).sfc",
            filename="Mario (USA) (Rev 1).sfc",
            extension=".sfc",
            system="snes",
            size_bytes=1000,
            canonical_title="Mario",
            regions=["USA"],
            revision="1"
        )

        rom_usa_rev0 = RomFile(
            path="path/to/Mario (USA).sfc",
            filename="Mario (USA).sfc",
            extension=".sfc",
            system="snes",
            size_bytes=1000,
            canonical_title="Mario",
            regions=["USA"],
            revision=None
        )

        rom_japan = RomFile(
            path="path/to/Mario (Japan).sfc",
            filename="Mario (Japan).sfc",
            extension=".sfc",
            system="snes",
            size_bytes=1000,
            canonical_title="Mario",
            regions=["Japan"],
            revision=None
        )

        rom_beta = RomFile(
            path="path/to/Mario (USA) (Beta).sfc",
            filename="Mario (USA) (Beta).sfc",
            extension=".sfc",
            system="snes",
            size_bytes=1000,
            canonical_title="Mario",
            regions=["USA"],
            tags=["beta"]
        )

        groups = OneGOneRPruner.process_1g1r([rom_usa_rev0, rom_japan, rom_usa_rev1, rom_beta], config)
        self.assertEqual(len(groups), 1)
        self.assertEqual(groups[0].recommended_keep, rom_usa_rev1.path)
        self.assertIn(rom_japan.path, groups[0].prune_paths)
        self.assertIn(rom_beta.path, groups[0].prune_paths)

    def test_deduper_by_hash(self):
        with tempfile.TemporaryDirectory() as td:
            f1 = os.path.join(td, "game1.nes")
            f2 = os.path.join(td, "game2.nes")
            content = b"IDENTICAL ROM DUMP" * 50
            with open(f1, "wb") as a, open(f2, "wb") as b:
                a.write(content)
                b.write(content)

            scanner = RomScanner()
            roms = scanner.scan_directory(td)
            self.assertEqual(len(roms), 2)

            dups = RomDeduper.find_duplicates_by_hash(roms, hash_algo="fast_md5")
            self.assertEqual(len(dups), 1)
            self.assertEqual(len(dups[0].files), 2)

    def test_gamelist_audit_and_clean(self):
        with tempfile.TemporaryDirectory() as td:
            xml_path = os.path.join(td, "gamelist.xml")
            existing_rom = os.path.join(td, "ExistingGame.sfc")
            with open(existing_rom, "wb") as f:
                f.write(b"ROM CONTENT")

            xml_content = """<?xml version="1.0"?>
<gameList>
    <game>
        <path>./ExistingGame.sfc</path>
        <name>Existing Game</name>
    </game>
    <game>
        <path>./DeadGame.sfc</path>
        <name>Dead Game</name>
    </game>
</gameList>"""
            with open(xml_path, "w", encoding="utf-8") as f:
                f.write(xml_content)

            issues = GamelistManager.audit_system(td, "snes")
            dead_issues = [i for i in issues if i.issue_type == "dead_entry"]
            self.assertEqual(len(dead_issues), 1)
            self.assertIn("DeadGame.sfc", dead_issues[0].details)

            removed = GamelistManager.clean_dead_entries(xml_path)
            self.assertEqual(removed, 1)

            tree = ET.parse(xml_path)
            games = tree.getroot().findall('game')
            self.assertEqual(len(games), 1)
            self.assertEqual(games[0].find('name').text, "Existing Game")

    def test_end_to_end_pipeline(self):
        with tempfile.TemporaryDirectory() as td:
            snes_dir = os.path.join(td, "snes")
            os.makedirs(snes_dir, exist_ok=True)

            f1 = os.path.join(snes_dir, "Super Mario World (USA) (Rev 1).sfc")
            f2 = os.path.join(snes_dir, "Super Mario World (Japan).sfc")
            f3 = os.path.join(snes_dir, "Super Mario World (USA) (Beta).sfc")

            with open(f1, "wb") as f: f.write(b"ROM 1" * 100)
            with open(f2, "wb") as f: f.write(b"ROM 2" * 100)
            with open(f3, "wb") as f: f.write(b"ROM 3" * 100)

            cfg = PipelineConfig(
                source_path=td,
                run_database_audit=False,
                run_dedup=False,
                run_1g1r=True,
                action_mode="dry_run"
            )

            orchestrator = PipelineOrchestrator(cfg)
            plan = orchestrator.run()

            self.assertEqual(plan.total_scanned, 3)
            self.assertEqual(plan.total_pruned_1g1r, 2)
            self.assertTrue(all(f1 != item.source_path for item in plan.items))

if __name__ == "__main__":
    unittest.main()
