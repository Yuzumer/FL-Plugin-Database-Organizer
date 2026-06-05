"""
Unit tests for fl_plugin_manager.py
Uses a mock directory structure in a temporary folder to test all functionalities.
"""

import os
import shutil
import tempfile
import unittest
from pathlib import Path
from fl_plugin_manager import (
    FLPluginManager,
    PluginTriplet,
    get_default_plugin_database_path,
    parse_nfo,
    calculate_file_hash,
    determine_type_and_format
)


class TestFLPluginManager(unittest.TestCase):

    def setUp(self):
        # Create a temporary directory structure to mock FL Studio database
        self.test_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.test_dir.name)
        
        # Setup folder structure
        self.installed_effects_vst3 = self.db_path / "Installed" / "Effects" / "VST3"
        self.installed_effects_vst = self.db_path / "Installed" / "Effects" / "VST"
        self.installed_generators_clap = self.db_path / "Installed" / "Generators" / "CLAP"
        
        self.custom_effects = self.db_path / "Effects" / "Favorites"
        self.custom_generators = self.db_path / "Generators" / "Synths"
        
        for folder in [
            self.installed_effects_vst3,
            self.installed_effects_vst,
            self.installed_generators_clap,
            self.custom_effects,
            self.custom_generators
        ]:
            folder.mkdir(parents=True, exist_ok=True)
            
        # Create mockup plugins
        # 1. Serum VST3 (No PNG)
        self.write_mock_file(self.installed_effects_vst3 / "Serum.fst", "Serum VST3 Bin")
        self.write_mock_file(self.installed_effects_vst3 / "Serum.nfo", "ps_file_vendorname_0=Xfer Records\nps_presetfilename=Serum.fst\n")
        
        # 2. Serum VST (Has PNG)
        self.write_mock_file(self.installed_effects_vst / "Serum.fst", "Serum VST Bin")
        self.write_mock_file(self.installed_effects_vst / "Serum.nfo", "ps_file_vendorname_0=Xfer Records\n")
        self.write_mock_file(self.installed_effects_vst / "Serum.png", "Serum PNG Content")
        
        # 3. Diva CLAP
        self.write_mock_file(self.installed_generators_clap / "Diva.fst", "Diva CLAP Bin")
        self.write_mock_file(self.installed_generators_clap / "Diva.nfo", "ps_file_vendorname_0=u-he\n")

    def tearDown(self):
        self.test_dir.cleanup()

    def write_mock_file(self, file_path: Path, content: str, encoding: str = 'utf-8'):
        with open(file_path, 'w', encoding=encoding) as f:
            f.write(content)

    def write_mock_binary_file(self, file_path: Path, content: bytes):
        with open(file_path, 'wb') as f:
            f.write(content)

    def test_default_path_detection(self):
        # Verify function runs without errors and returns a Path
        path = get_default_plugin_database_path()
        self.assertIsInstance(path, Path)

    def test_parse_nfo(self):
        # 1. Normal UTF-8
        nfo_path = self.db_path / "test_utf8.nfo"
        self.write_mock_file(nfo_path, "key1=value1\n; comment\nkey2=value2")
        meta = parse_nfo(nfo_path)
        self.assertEqual(meta.get("key1"), "value1")
        self.assertEqual(meta.get("key2"), "value2")
        self.assertNotIn("comment", meta)
        
        # 2. UTF-16
        nfo_path_utf16 = self.db_path / "test_utf16.nfo"
        self.write_mock_file(nfo_path_utf16, "key1=value_utf16\nkey2=val2", encoding='utf-16')
        meta_utf16 = parse_nfo(nfo_path_utf16)
        self.assertEqual(meta_utf16.get("key1"), "value_utf16")
        self.assertEqual(meta_utf16.get("key2"), "val2")
        
        # 3. Non-existent file
        self.assertEqual(parse_nfo(self.db_path / "does_not_exist.nfo"), {})
        
        # 4. Corrupted/Empty file
        corrupt_path = self.db_path / "corrupt.nfo"
        self.write_mock_binary_file(corrupt_path, b"\xff\xfe\x00\x00\xff\xff\x00")
        meta_corrupt = parse_nfo(corrupt_path)
        self.assertIsInstance(meta_corrupt, dict)

    def test_calculate_file_hash(self):
        file_path = self.db_path / "hash_test.txt"
        self.write_mock_file(file_path, "hello world")
        h1 = calculate_file_hash(file_path)
        self.assertIsNotNone(h1)
        
        # Non-existent
        self.assertIsNone(calculate_file_hash(self.db_path / "missing.txt"))

    def test_determine_type_and_format(self):
        t1, f1 = determine_type_and_format(self.installed_effects_vst3 / "Serum.fst", self.db_path)
        self.assertEqual(t1, "Effect")
        self.assertEqual(f1, "VST3")
        
        t2, f2 = determine_type_and_format(self.installed_generators_clap / "Diva.fst", self.db_path)
        self.assertEqual(t2, "Generator")
        self.assertEqual(f2, "CLAP")

    def test_scan_and_deduplicate(self):
        manager = FLPluginManager(db_path=self.db_path)
        manager.scan()
        
        # Should have found 3 installed triplets: Serum VST3, Serum VST, Diva CLAP
        self.assertEqual(len(manager.installed_triplets), 3)
        
        # De-duplication active triplets:
        # Serum active should be VST3 (VST3 > CLAP > VST > Fruity)
        active_serum = manager.active_installed_triplets.get(("Serum", "Effect"))
        self.assertIsNotNone(active_serum)
        self.assertEqual(active_serum.format, "VST3")
        self.assertEqual(active_serum.vendor, "Xfer Records")
        
        # Verify fallback thumbnail resolution: VST3 has no png, but active_serum should point to VST png
        vst_png = self.installed_effects_vst / "Serum.png"
        self.assertEqual(active_serum.resolved_png_path, vst_png.resolve())
        
        # Diva CLAP
        active_diva = manager.active_installed_triplets.get(("Diva", "Generator"))
        self.assertIsNotNone(active_diva)
        self.assertEqual(active_diva.format, "CLAP")
        self.assertEqual(active_diva.vendor, "u-he")

    def test_copy_plugin_with_fallback_thumbnail(self):
        manager = FLPluginManager(db_path=self.db_path)
        manager.scan()
        
        # Get active Serum (VST3 with VST fallback thumbnail)
        active_serum = manager.active_installed_triplets.get(("Serum", "Effect"))
        self.assertIsNotNone(active_serum)
        
        # Copy to custom folder
        dest_rel_path = Path("Effects") / "Favorites"
        copied_fst, copied_nfo, copied_png = manager.copy_plugin(active_serum, dest_rel_path)
        # Worker rescans after file ops; replicate that in tests
        manager.scan()
        
        # Check files were created at destination
        self.assertTrue(copied_fst.exists())
        self.assertTrue(copied_nfo.exists())
        self.assertTrue(copied_png.exists())
        
        self.assertEqual(copied_fst.name, "Serum.fst")
        self.assertEqual(copied_nfo.name, "Serum.nfo")
        self.assertEqual(copied_png.name, "Serum.png")
        
        # Ensure the .nfo file contains the Bitmap key pointing to Serum.png
        nfo_meta = parse_nfo(copied_nfo)
        self.assertEqual(nfo_meta.get("Bitmap"), "Serum.png")
        
        # Ensure database scan has run and status is categorized
        active_serum = manager.active_installed_triplets.get(("Serum", "Effect"))
        self.assertEqual(active_serum.status, "Categorized")
        self.assertIn(dest_rel_path, active_serum.custom_paths)
        
        # Inspect Tree Indexer
        self.assertIsNotNone(manager.effects_tree)
        # Tree should have Favorites folder which contains Serum triplet
        fav_node = None
        for folder in manager.effects_tree.subfolders:
            if folder.name == "Favorites":
                fav_node = folder
                break
        self.assertIsNotNone(fav_node)
        self.assertEqual(len(fav_node.plugins), 1)
        self.assertEqual(fav_node.plugins[0].name, "Serum")

    def test_move_and_delete_plugin(self):
        manager = FLPluginManager(db_path=self.db_path)
        manager.scan()
        
        active_serum = manager.active_installed_triplets.get(("Serum", "Effect"))
        
        # Copy first
        dest_rel_path = Path("Effects") / "Favorites"
        copied_fst, _, _ = manager.copy_plugin(active_serum, dest_rel_path)
        # Worker rescans after file ops; replicate that in tests
        manager.scan()
        
        self.assertTrue(copied_fst.exists())
        active_serum = manager.active_installed_triplets.get(("Serum", "Effect"))
        self.assertEqual(active_serum.status, "Categorized")
        
        # Move to a new folder
        new_dest_rel_path = Path("Effects") / "Reverbs"
        moved_fst, moved_nfo, moved_png = manager.move_plugin(copied_fst, new_dest_rel_path)
        manager.scan()
        
        # Verify old files deleted
        self.assertFalse(copied_fst.exists())
        
        # Verify new files exist
        self.assertTrue(moved_fst.exists())
        self.assertTrue(moved_nfo.exists())
        self.assertTrue(moved_png.exists())
        
        # Check scan updated relationships — Serum should be in Reverbs now
        active_serum = manager.active_installed_triplets.get(("Serum", "Effect"))
        self.assertEqual(active_serum.status, "Categorized")
        self.assertIn(new_dest_rel_path, active_serum.custom_paths)
        self.assertNotIn(dest_rel_path, active_serum.custom_paths)
        
        # Delete plugin
        manager.delete_plugin(moved_fst)
        manager.scan()
        
        # Verify files deleted
        self.assertFalse(moved_fst.exists())
        self.assertFalse(moved_nfo.exists())
        self.assertFalse(moved_png.exists())
        
        # Verify status is Uncategorized again
        active_serum = manager.active_installed_triplets.get(("Serum", "Effect"))
        self.assertEqual(active_serum.status, "Uncategorized")
        self.assertEqual(len(active_serum.custom_paths), 0)

    def test_rename_triplet(self):
        from app import rename_triplet
        
        # Setup files to rename
        preset = self.db_path / "rename_me.fst"
        nfo = self.db_path / "rename_me.nfo"
        png = self.db_path / "rename_me.png"
        
        self.write_mock_file(preset, "bin")
        self.write_mock_file(nfo, "nfo")
        self.write_mock_file(png, "png")
        
        rename_triplet(preset, "new_name")
        
        self.assertFalse(preset.exists())
        self.assertFalse(nfo.exists())
        self.assertFalse(png.exists())
        
        self.assertTrue((self.db_path / "new_name.fst").exists())
        self.assertTrue((self.db_path / "new_name.nfo").exists())
        self.assertTrue((self.db_path / "new_name.png").exists())


if __name__ == "__main__":
    unittest.main()
