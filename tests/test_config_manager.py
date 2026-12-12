from __future__ import annotations

import json
import tempfile
import unittest
import zipfile
from pathlib import Path

from config_manager import MascotConfigManager


class ActionZipSafetyTests(unittest.TestCase):
    def test_path_traversal_is_rejected(self):
        with tempfile.TemporaryDirectory() as root_name:
            root = Path(root_name)
            archive_path = root / "bad.zip"
            with zipfile.ZipFile(archive_path, "w") as archive:
                archive.writestr("../escape.txt", "blocked")
                archive.writestr("config.json", json.dumps({"action_id": "walk_12345678", "action_name": "walk"}))

            manager = MascotConfigManager(str(root))
            self.assertFalse(manager.import_action_zip(str(archive_path)))
            self.assertFalse((root.parent / "escape.txt").exists())

    def test_incomplete_frame_package_is_rejected_before_backup(self):
        with tempfile.TemporaryDirectory() as root_name:
            root = Path(root_name)
            archive_path = root / "incomplete.zip"
            with zipfile.ZipFile(archive_path, "w") as archive:
                archive.writestr("config.json", json.dumps({"action_id": "walk_12345678", "action_name": "walk"}))
                archive.writestr("frame_0.png", b"not-a-real-frame")

            manager = MascotConfigManager(str(root))
            self.assertFalse(manager.import_action_zip(str(archive_path)))
            self.assertFalse(manager._backup_done)


class MascotAssetRepairTests(unittest.TestCase):
    def _make_manager(self, root: Path, image_name: str) -> MascotConfigManager:
        pet_root = root / "苗苗桌宠Shimeji"
        conf_dir = pet_root / "img" / "MiaoMiao" / "conf"
        conf_dir.mkdir(parents=True)
        (conf_dir / "actions.xml").write_text(
            f'<Mascot><ActionList><Pose Image="/{image_name}" /></ActionList></Mascot>',
            encoding="utf-8",
        )
        return MascotConfigManager(str(root))

    def test_legacy_root_frame_is_copied_back_to_character_folder(self):
        with tempfile.TemporaryDirectory() as root_name:
            root = Path(root_name)
            image_name = "shime_dance_6dcfeed4_0.png"
            manager = self._make_manager(root, image_name)
            legacy_frame = Path(manager.shimeji_dir) / image_name
            legacy_frame.write_bytes(b"legacy-frame")

            remaining = manager._repair_legacy_pose_images()

            repaired_frame = Path(manager.shimeji_dir) / "img" / "MiaoMiao" / image_name
            self.assertEqual(remaining, [])
            self.assertEqual(repaired_frame.read_bytes(), b"legacy-frame")
            self.assertTrue(legacy_frame.exists())

    def test_missing_frame_is_reported_when_no_legacy_copy_exists(self):
        with tempfile.TemporaryDirectory() as root_name:
            root = Path(root_name)
            image_name = "shime_missing_0.png"
            manager = self._make_manager(root, image_name)

            self.assertEqual(manager._repair_legacy_pose_images(), [image_name])


class DuplicateActionRepairTests(unittest.TestCase):
    def _make_manager(self, root: Path, actions_content: str) -> MascotConfigManager:
        manager = MascotConfigManager(str(root))
        conf_dir = Path(manager.actions_xml_path).parent
        conf_dir.mkdir(parents=True)
        (conf_dir / "actions.xml").write_text(actions_content, encoding="utf-8")
        return manager

    def test_reimport_removes_old_action_and_sequence_definitions(self):
        action_id = "sleep_1e565ed1"
        content = (
            '<Mascot><ActionList>'
            '<Action Name="MiaoMiao_Action_sleep_1e565ed1"><Animation /></Action>'
            '</ActionList><ActionList>'
            '<Action Name="MiaoMiao_Behavior_sleep_1e565ed1"><ActionReference Name="Stand" /></Action>'
            '</ActionList></Mascot>'
        )

        cleaned, removed = MascotConfigManager._remove_custom_action_definitions(content, action_id)

        self.assertEqual(removed, 2)
        self.assertNotIn("MiaoMiao_Action_sleep_1e565ed1", cleaned)
        self.assertNotIn("MiaoMiao_Behavior_sleep_1e565ed1", cleaned)

    def test_duplicate_repair_keeps_only_the_latest_definition(self):
        content = (
            '<Mascot><ActionList>'
            '<Action Name="MiaoMiao_Action_sleep_1e565ed1"><Animation id="old" /></Action>'
            '<Action Name="MiaoMiao_Action_sleep_1e565ed1"><Animation id="latest" /></Action>'
            '</ActionList><ActionList>'
            '<Action Name="MiaoMiao_Behavior_sleep_1e565ed1"><ActionReference Name="old" /></Action>'
            '<Action Name="MiaoMiao_Behavior_sleep_1e565ed1"><ActionReference Name="latest" /></Action>'
            '</ActionList></Mascot>'
        )
        with tempfile.TemporaryDirectory() as root_name:
            manager = self._make_manager(Path(root_name), content)

            repaired = manager._repair_duplicate_custom_action_definitions()
            repaired_content = Path(manager.actions_xml_path).read_text(encoding="utf-8")

            self.assertEqual(
                repaired,
                ["MiaoMiao_Action_sleep_1e565ed1", "MiaoMiao_Behavior_sleep_1e565ed1"],
            )
            self.assertEqual(repaired_content.count("MiaoMiao_Action_sleep_1e565ed1"), 1)
            self.assertEqual(repaired_content.count("MiaoMiao_Behavior_sleep_1e565ed1"), 1)
            self.assertIn('id="latest"', repaired_content)
            self.assertIn('Name="latest"', repaired_content)
            self.assertNotIn('id="old"', repaired_content)


if __name__ == "__main__":
    unittest.main()
