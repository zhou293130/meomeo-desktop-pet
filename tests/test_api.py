from __future__ import annotations

import asyncio
import tempfile
import unittest
from pathlib import Path

from fastapi import HTTPException

import saas_server
from action_library import ActionLibrary
from saas_server import (
    convert_video,
    create_action_library_item,
    delete_action_library_item,
    generate_action,
    get_action_library,
    health,
    providers_catalog,
    qwebchannel_script,
    update_action_library_item,
)


class LocalApiTests(unittest.TestCase):
    def test_provider_catalog_defaults_to_h3(self):
        payload = providers_catalog()
        self.assertEqual(payload["default_provider"], "minimax")
        self.assertEqual(payload["default_model"], "minimax-h3")
        self.assertEqual(payload["providers"][0]["models"][0]["api_model"], "MiniMax-H3")

    def test_health_identifies_current_process(self):
        payload = health()
        self.assertEqual(payload["app"], "MEOMEO")
        self.assertIn("instance_id", payload)
        self.assertIsInstance(payload["process_id"], int)

    def test_qwebchannel_bridge_script_is_served(self):
        response = qwebchannel_script()
        self.assertIn("QWebChannel", Path(response.path).read_text(encoding="utf-8"))

    def test_seedance_25_is_available_before_photo_validation(self):
        with self.assertRaises(HTTPException) as caught:
            asyncio.run(generate_action(
                provider_id="volcengine", model_id="seedance-2.5", api_key="not-used",
                pet_type="dog", image_prompt="dog sitting", video_prompt="dog waving",
                template="paw_wave", file1=None, file2=None, file3=None,
            ))
        self.assertEqual(caught.exception.status_code, 400)
        self.assertIn("至少上传", caught.exception.detail)

    def test_generate_requires_a_photo(self):
        with self.assertRaises(HTTPException) as caught:
            asyncio.run(generate_action(
                provider_id="minimax", model_id="minimax-h3", api_key="not-used",
                pet_type="cat", image_prompt="cat sitting", video_prompt="cat blinking",
                template="breath", file1=None, file2=None, file3=None,
            ))
        self.assertEqual(caught.exception.status_code, 400)
        self.assertIn("至少上传", caught.exception.detail)

    def test_convert_rejects_arbitrary_video_url_or_id(self):
        with self.assertRaises(HTTPException) as caught:
            asyncio.run(convert_video(
                video_id="http://example.com/video.mp4", template="walk", template_name="walk"
            ))
        self.assertEqual(caught.exception.status_code, 400)

    def test_action_library_api_only_changes_generation_templates(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            previous_library = saas_server.action_library
            saas_server.action_library = ActionLibrary(Path(temp_dir) / "action_library.json")
            try:
                seeded = get_action_library()
                self.assertTrue(any(item["id"] == "dog_sniff" for item in seeded["actions"]))

                created = create_action_library_item({
                    "species": "dog",
                    "language": "zh",
                    "name": "等主人回家",
                    "image_prompt": "狗狗坐在门边。",
                    "video_prompt": "狗狗安静抬头，轻轻摇尾巴后回到原位。",
                })["action"]
                self.assertTrue(created["id"].startswith("user_dog_"))

                updated = update_action_library_item(created["id"], {
                    "species": "dog",
                    "language": "zh",
                    "name": "等主人回家（摇尾巴）",
                    "image_prompt": "狗狗坐在门边。",
                    "video_prompt": "狗狗安静抬头，平缓摇尾巴后回到原位。",
                })["action"]
                self.assertEqual(updated["name_zh"], "等主人回家（摇尾巴）")

                self.assertEqual(delete_action_library_item(created["id"])["status"], "success")
                remaining = get_action_library()["actions"]
                self.assertNotIn(created["id"], {item["id"] for item in remaining})
            finally:
                saas_server.action_library = previous_library


if __name__ == "__main__":
    unittest.main()
