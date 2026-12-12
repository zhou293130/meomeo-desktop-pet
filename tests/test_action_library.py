from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from action_library import ActionLibrary, ActionLibraryError


class ActionLibraryTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.library_path = Path(self.temp_dir.name) / "action_library.json"
        self.library = ActionLibrary(self.library_path)

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_first_load_seeds_separate_cat_and_dog_libraries(self):
        actions = self.library.list_actions()
        cat_ids = {item["id"] for item in actions if item["species"] == "cat"}
        dog_ids = {item["id"] for item in actions if item["species"] == "dog"}

        self.assertIn("cat_knead", cat_ids)
        self.assertIn("dog_sniff", dog_ids)
        self.assertIn("dog_play_bow", dog_ids)
        self.assertNotIn("cat_knead", dog_ids)
        self.assertNotIn("cat_loaf", dog_ids)
        self.assertNotIn("box_sit", dog_ids)

    def test_user_action_requires_name_and_motion_prompt(self):
        with self.assertRaisesRegex(ActionLibraryError, "动作名称"):
            self.library.create({"species": "dog", "language": "zh", "name": "", "video_prompt": "狗狗摇尾巴"})
        with self.assertRaisesRegex(ActionLibraryError, "动作过程"):
            self.library.create({"species": "dog", "language": "zh", "name": "摇尾巴", "video_prompt": ""})

    def test_delete_only_changes_generation_library(self):
        mapping_path = Path(self.temp_dir.name) / "mapping_config.json"
        mapping_payload = {"installed_actions": ["保留的橘猫动作"]}
        mapping_path.write_text(json.dumps(mapping_payload, ensure_ascii=False), encoding="utf-8")

        action = self.library.create({
            "species": "dog",
            "language": "zh",
            "name": "轻轻摇尾巴",
            "image_prompt": "狗狗四脚站立。",
            "video_prompt": "狗狗放松地轻轻摇尾巴后回到原位。",
        })
        self.library.delete(action["id"])

        self.assertNotIn(action["id"], {item["id"] for item in self.library.list_actions()})
        self.assertEqual(json.loads(mapping_path.read_text(encoding="utf-8")), mapping_payload)

    def test_edit_preserves_the_other_language_fallback(self):
        action = self.library.create({
            "species": "cat",
            "language": "zh",
            "name": "望向窗外",
            "image_prompt": "猫咪坐好。",
            "video_prompt": "猫咪转头看向一侧后回正。",
        })
        updated = self.library.update(action["id"], {
            "species": "cat",
            "language": "en",
            "name": "Look by the Window",
            "image_prompt": "The cat sits still.",
            "video_prompt": "The cat looks to one side, then returns to center.",
        })

        self.assertEqual(updated["name_zh"], "望向窗外")
        self.assertEqual(updated["name_en"], "Look by the Window")
        self.assertEqual(updated["species"], "cat")

    def test_v1_library_restores_legacy_cat_actions_once_without_touching_user_actions(self):
        self.library_path.write_text(json.dumps({
            "version": 1,
            "actions": [{
                "id": "user_cat_kept",
                "species": "cat",
                "name_zh": "我的橘猫动作",
                "name_en": "My Orange Cat Action",
                "image_prompt_zh": "橘猫坐好。",
                "image_prompt_en": "An orange cat sits.",
                "video_prompt_zh": "橘猫轻轻摆尾。",
                "video_prompt_en": "The orange cat gently wags its tail.",
            }],
        }, ensure_ascii=False), encoding="utf-8")

        actions = self.library.list_actions()
        ids = {item["id"] for item in actions}
        self.assertIn("user_cat_kept", ids)
        self.assertIn("cat_box", ids)
        self.assertIn("cat_wall_climb", ids)
        migrated = json.loads(self.library_path.read_text(encoding="utf-8"))
        self.assertEqual(migrated["version"], 1)
        self.assertTrue(migrated["legacy_cat_actions_restored"])

        self.library.delete("cat_box")
        self.assertNotIn("cat_box", {item["id"] for item in self.library.list_actions()})


if __name__ == "__main__":
    unittest.main()
