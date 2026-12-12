from __future__ import annotations

import time

from .base import BaseVideoProvider
from .types import GenerationInput, ProviderError


class VolcengineProvider(BaseVideoProvider):
    provider_id = "volcengine"

    def generate(self, request: GenerationInput) -> str:
        # 当前火山入口维持已经测试过的 720p、5 秒，不把未知参数传给用户账号。
        duration = request.duration if request.duration == 5 else 5
        resolution = request.resolution if request.resolution == "720p" else "720p"
        content: list[dict] = [{"type": "text", "text": request.prompt}]
        for image in request.images:
            content.append({
                "type": "image_url",
                "image_url": {"url": self.image_to_data_url(image)},
                "role": "reference_image",
            })

        payload = {
            "model": request.model_id,
            "content": content,
            "resolution": resolution,
            "ratio": request.ratio,
            "duration": duration,
            "generate_audio": bool(request.generate_audio),
            "watermark": False,
        }
        endpoint = f"{self.base_url}/api/v3/contents/generations/tasks"
        result = self.request_json(
            "POST",
            endpoint,
            api_key=request.api_key,
            json=payload,
            timeout=90,
        )
        task_id = str(result.get("id") or "").strip()
        if not task_id:
            raise ProviderError("火山方舟没有返回任务编号，请稍后重试。", code="missing_task_id")
        return self._wait_for_video(endpoint, task_id, request.api_key)

    def _wait_for_video(self, endpoint: str, task_id: str, api_key: str) -> str:
        deadline = time.monotonic() + 15 * 60
        while time.monotonic() < deadline:
            task = self.request_json(
                "GET",
                f"{endpoint}/{task_id}",
                api_key=api_key,
                timeout=45,
            )
            status = str(task.get("status") or "").lower()
            if status == "succeeded":
                video_url = str((task.get("content") or {}).get("video_url") or "").strip()
                if video_url:
                    return video_url
                raise ProviderError("火山方舟任务已完成，但没有返回视频地址。", code="missing_video_url")
            if status in {"failed", "cancelled", "expired"}:
                error = task.get("error") or {}
                message = str(error.get("message") or "Seedance 视频生成失败，请调整图片或动作后重试。")
                raise ProviderError(message, code="generation_failed", status_code=422)
            self.sleep(8)
        raise ProviderError("Seedance 生成时间过长，请稍后在火山方舟控制台查看任务。", code="generation_timeout", status_code=504)
