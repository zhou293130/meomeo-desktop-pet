from __future__ import annotations

import unittest

from providers.catalog import get_catalog, get_model
from providers.minimax import MiniMaxProvider
from providers.types import GenerationInput, ImageInput, ProviderError
from providers.volcengine import VolcengineProvider


class FakeResponse:
    def __init__(self, status_code: int, payload: dict):
        self.status_code = status_code
        self._payload = payload

    def json(self) -> dict:
        return self._payload


class FakeSession:
    def __init__(self, responses: list[FakeResponse]):
        self.responses = list(responses)
        self.calls: list[dict] = []

    def request(self, method: str, url: str, **kwargs):
        self.calls.append({"method": method, "url": url, **kwargs})
        if not self.responses:
            raise AssertionError("测试响应数量不足")
        return self.responses.pop(0)


def make_request(model_id: str, *, images: tuple[ImageInput, ...] | None = None) -> GenerationInput:
    return GenerationInput(
        api_key="test-key",
        model_id=model_id,
        prompt="固定镜头，宠物在纯白背景上走路。",
        images=images or (ImageInput("pet.png", "image/png", b"fake-image"),),
        duration=5,
        ratio="1:1",
    )


class MiniMaxProviderTests(unittest.TestCase):
    def test_h3_create_and_query_payload(self):
        session = FakeSession([
            FakeResponse(200, {"task_id": "task-h3"}),
            FakeResponse(200, {
                "task": {
                    "id": "task-h3",
                    "status": "succeeded",
                    "content": {"url": "https://cdn.example/h3-video.mp4"},
                }
            }),
        ])
        provider = MiniMaxProvider("https://api.minimaxi.com", session=session)

        result = provider.generate(make_request("MiniMax-H3"))

        self.assertEqual(result, "https://cdn.example/h3-video.mp4")
        create_call = session.calls[0]
        self.assertEqual(create_call["url"], "https://api.minimaxi.com/v2/video_generation")
        self.assertEqual(create_call["json"]["model"], "MiniMax-H3")
        self.assertEqual(create_call["json"]["resolution"], "768P")
        self.assertEqual(create_call["json"]["duration"], 5)
        self.assertEqual(create_call["json"]["content"][0]["type"], "text")
        first_frame = create_call["json"]["content"][1]
        self.assertEqual(first_frame["role"], "first_frame")
        self.assertTrue(first_frame["image_url"]["url"].startswith("data:image/png;base64,"))
        self.assertNotIn("test-key", str(create_call["json"]))
        self.assertEqual(
            session.calls[1]["url"],
            "https://api.minimaxi.com/v2/query/video_generation/task-h3",
        )

    def test_h3_sends_side_and_back_as_reference_images(self):
        session = FakeSession([
            FakeResponse(200, {"task_id": "task-h3"}),
            FakeResponse(200, {"task": {"status": "succeeded", "content": {"url": "https://cdn.example/h3-video.mp4"}}}),
        ])
        provider = MiniMaxProvider("https://api.minimaxi.com", session=session)
        images = (
            ImageInput("front.png", "image/png", b"front"),
            ImageInput("side.png", "image/png", b"side"),
            ImageInput("back.png", "image/png", b"back"),
        )

        provider.generate(make_request("MiniMax-H3", images=images))

        content = session.calls[0]["json"]["content"]
        self.assertEqual([item.get("role") for item in content], [None, "first_frame", "reference_image", "reference_image"])

    def test_h3_honors_selected_duration_and_resolution(self):
        session = FakeSession([
            FakeResponse(200, {"task_id": "task-h3-2k"}),
            FakeResponse(200, {"task": {"status": "succeeded", "content": {"url": "https://cdn.example/h3-2k.mp4"}}}),
        ])
        provider = MiniMaxProvider("https://api.minimaxi.com", session=session)
        base = make_request("MiniMax-H3")
        request = GenerationInput(
            api_key=base.api_key,
            model_id=base.model_id,
            prompt=base.prompt,
            images=base.images,
            duration=15,
            resolution="2K",
            ratio=base.ratio,
        )

        provider.generate(request)

        self.assertEqual(session.calls[0]["json"]["duration"], 15)
        self.assertEqual(session.calls[0]["json"]["resolution"], "2K")

    def test_h3_task_error_is_plain_language(self):
        session = FakeSession([
            FakeResponse(200, {"task_id": "task-h3-failed"}),
            FakeResponse(200, {
                "task": {
                    "id": "task-h3-failed",
                    "status": "failed",
                    "error": {"code": "1026", "message": "video description contains sensitive content"},
                }
            }),
        ])
        provider = MiniMaxProvider("https://api.minimaxi.com", session=session)

        with self.assertRaisesRegex(ProviderError, "可能触发厂家内容审核"):
            provider.generate(make_request("MiniMax-H3"))

    def test_key_error_is_plain_language(self):
        session = FakeSession([FakeResponse(401, {"error": {"message": "unauthorized"}})])
        provider = MiniMaxProvider("https://api.minimaxi.com", session=session)

        with self.assertRaisesRegex(ProviderError, "API Key 无效"):
            provider.generate(make_request("MiniMax-H3"))

    def test_business_key_error_is_plain_language(self):
        session = FakeSession([FakeResponse(200, {
            "base_resp": {"status_code": 1004, "status_msg": "login fail: API secret key required"}
        })])
        provider = MiniMaxProvider("https://api.minimaxi.com", session=session)

        with self.assertRaisesRegex(ProviderError, "API Key 无效"):
            provider.generate(make_request("MiniMax-H3"))

    def test_http_balance_error_is_plain_language(self):
        session = FakeSession([FakeResponse(402, {"error": {"message": "insufficient balance"}})])
        provider = MiniMaxProvider("https://api.minimaxi.com", session=session)

        with self.assertRaisesRegex(ProviderError, "余额不足：请前往MiniMax账户充值"):
            provider.generate(make_request("MiniMax-H3"))

    def test_business_balance_error_is_plain_language(self):
        session = FakeSession([FakeResponse(200, {
            "base_resp": {"status_code": 1008, "status_msg": "insufficient balance"}
        })])
        provider = MiniMaxProvider("https://api.minimaxi.com", session=session)

        with self.assertRaisesRegex(ProviderError, "余额不足：请前往MiniMax账户充值"):
            provider.generate(make_request("MiniMax-H3"))


class VolcengineProviderTests(unittest.TestCase):
    def test_seedance_create_and_query_payload(self):
        for api_model in ("doubao-seedance-2-5-260628", "doubao-seedance-2-0-260128"):
            with self.subTest(api_model=api_model):
                session = FakeSession([
                    FakeResponse(200, {"id": "task-2"}),
                    FakeResponse(200, {
                        "status": "succeeded", "content": {"video_url": "https://cdn.example/seedance.mp4"}
                    }),
                ])
                provider = VolcengineProvider("https://ark.cn-beijing.volces.com", session=session)

                result = provider.generate(make_request(api_model))

                self.assertEqual(result, "https://cdn.example/seedance.mp4")
                create_call = session.calls[0]
                self.assertEqual(
                    create_call["url"],
                    "https://ark.cn-beijing.volces.com/api/v3/contents/generations/tasks",
                )
                self.assertEqual(create_call["json"]["model"], api_model)
                self.assertEqual(create_call["json"]["resolution"], "720p")
                self.assertFalse(create_call["json"]["generate_audio"])

    def test_seedance_can_request_audio_when_explicitly_enabled(self):
        session = FakeSession([
            FakeResponse(200, {"id": "task-audio"}),
            FakeResponse(200, {"status": "succeeded", "content": {"video_url": "https://cdn.example/audio.mp4"}}),
        ])
        provider = VolcengineProvider("https://ark.cn-beijing.volces.com", session=session)
        request = make_request("doubao-seedance-2-0-260128")
        request = GenerationInput(
            api_key=request.api_key,
            model_id=request.model_id,
            prompt=request.prompt,
            images=request.images,
            duration=request.duration,
            ratio=request.ratio,
            generate_audio=True,
        )

        provider.generate(request)

        self.assertTrue(session.calls[0]["json"]["generate_audio"])


class CatalogTests(unittest.TestCase):
    def test_built_in_providers_include_tutorial_and_console_links(self):
        providers = {item["id"]: item for item in get_catalog()}

        self.assertEqual(providers["minimax"]["models"][0]["api_model"], "MiniMax-H3")
        self.assertEqual(len(providers["minimax"]["models"]), 1)
        self.assertEqual(providers["volcengine"]["models"][0]["api_model"], "doubao-seedance-2-5-260628")
        self.assertEqual(providers["volcengine"]["models"][1]["api_model"], "doubao-seedance-2-0-260128")
        for provider in providers.values():
            self.assertTrue(provider["base_url"].startswith("https://"))
            self.assertTrue(provider["key_tutorial_url"].startswith("https://"))
            self.assertTrue(provider["key_console_url"].startswith("https://"))

    def test_seedance_25_is_enabled_with_official_model_id(self):
        model = get_model("volcengine", "seedance-2.5")

        self.assertTrue(model["enabled"])
        self.assertEqual(model["api_model"], "doubao-seedance-2-5-260628")


if __name__ == "__main__":
    unittest.main()
