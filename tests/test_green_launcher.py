from __future__ import annotations

import unittest
from pathlib import Path


项目根目录 = Path(__file__).resolve().parents[1]


class GreenLauncherTests(unittest.TestCase):
    def test_root_has_two_clear_green_entry_executables(self):
        self.assertTrue((项目根目录 / "MeoMeo桌宠.exe").is_file())
        self.assertTrue((项目根目录 / "MEO桌宠运行器.exe").is_file())
        self.assertEqual(list(项目根目录.glob("*.bat")), [])

    def test_launcher_skips_pip_and_hides_console(self):
        source = (项目根目录 / "开发者工具" / "绿色版启动器" / "MeoMeoLauncher.cs").read_text(encoding="utf-8")

        self.assertIn("CreateRuntimeLink", source)
        self.assertNotIn("DefineDosDevice", source)
        self.assertIn("CreateNoWindow = true", source)
        self.assertIn(".venv", source)
        self.assertIn("MEOMEO_INSTANCE_ID", source)
        self.assertIn("REQUESTS_CA_BUNDLE", source)
        self.assertIn("cacert.pem", source)
        self.assertIn("FindMeoMeoMainWindow", source)
        self.assertIn("Process.GetProcesses()", source)
        self.assertIn("splash.Hide()", source)
        self.assertNotIn("pip install", source)
        self.assertNotIn(".bat", source)

    def test_client_cleans_stale_backend_process_tree(self):
        source = (项目根目录 / "MiaoMiaoStudio.py").read_text(encoding="utf-8")

        self.assertIn("ensure_local_server", source)
        self.assertIn('["taskkill", "/PID", str(pid), "/T", "/F"]', source)
        self.assertIn("instance_id", source)
        self.assertIn("StartupChoiceDialog", source)
        self.assertIn("start_desktop_pet", source)
        self.assertIn('"--direct"', source)

    def test_default_window_is_compact(self):
        source = (项目根目录 / "MiaoMiaoStudio.py").read_text(encoding="utf-8")

        self.assertIn("self.resize(1160, 650)", source)
        self.assertIn("self.setMinimumSize(980, 620)", source)

    def test_photo_preview_is_not_cropped_and_dog_prompts_are_independent(self):
        source = (项目根目录 / "web_demo" / "index.html").read_text(encoding="utf-8")

        self.assertIn("object-fit: contain", source)
        self.assertNotIn("img.photo-preview { position: absolute; inset: 0; width: 100%; height: 100%; object-fit: cover", source)
        self.assertIn("const speciesPromptOverrides", source)
        self.assertIn('dog_play_bow', source)
        self.assertIn('dog_high_five', source)
        self.assertIn('MiniMax-H3', source)
        self.assertNotIn('MiniMax-Hailuo-2.3', source)
        self.assertIn('今天想为 TA 做什么动作？', source)
        self.assertIn('火山 Key 教程', source)
        self.assertIn('MiniMax Key 教程', source)
        self.assertIn('volcengine-key-guide', source)
        self.assertIn('minimax-key-guide', source)
        self.assertIn('result-view .video-frame { height: 370px', source)
        self.assertNotIn('今天想让 TA 做什么？', source)
        self.assertNotIn('body { overflow-y: hidden; }', source)
        self.assertNotIn('if (wanted === "minimax-h3") wanted = "minimax-hailuo-2.3"', source)


if __name__ == "__main__":
    unittest.main()
