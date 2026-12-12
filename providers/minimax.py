from __future__ import annotations

import logging
import time

from .base import BaseVideoProvider
from .types import GenerationInput, ProviderError


logger = logging.getLogger("meomeo.providers")


class MiniMaxProvider(BaseVideoProvider):
    provider_id = "minimax"

    def generate(self, request: GenerationInput) -> str:
        if not request.images:
            raise ProviderError("MiniMax 图生视频至少需要一张正面照片。", code="missing_first_frame", status_code=400)

        return self._generate_h3(request)

    def _generate_h3(self, request: GenerationInput) -> str:
        """调用 H3 V2 图生视频接口；首张照片作为视频首帧。"""
        # MEOMEO 界面仅提供 5 / 10 / 15 秒；这里仍做一次后端兜底。
        duration = request.duration if request.duration in {5, 10, 15} else 5
        resolution = request.resolution if request.resolution in {"768P", "2K"} else "768P"
        content = [
            {"type": "text", "text": request.prompt},
            {
                "type": "image_url",
                "image_url": {"url": self.image_to_data_url(request.images[0])},
                "role": "first_frame",
            },
        ]
        # H3 supports additional reference images.  The first upload fixes the
        # starting frame; optional side/back uploads help it retain the same pet.
        for image in request.images[1:]:
            content.append(
                {
                    "type": "image_url",
                    "image_url": {"url": self.image_to_data_url(image)},
                    "role": "reference_image",
                }
            )

        payload = {
            "model": request.model_id,
            "content": content,
            "resolution": resolution,
            "duration": duration,
        }
        result = self.request_json(
            "POST",
            f"{self.base_url}/v2/video_generation",
            api_key=request.api_key,
            json=payload,
            timeout=90,
        )
        task_id = str(result.get("task_id") or "").strip()
        if not task_id:
            raise ProviderError("MiniMax H3 没有返回任务编号，请稍后重试。", code="missing_task_id")
        return self._wait_for_h3_video(task_id, request.api_key)

    def _wait_for_h3_video(self, task_id: str, api_key: str) -> str:
        deadline = time.monotonic() + 15 * 60
        while time.monotonic() < deadline:
            result = self.request_json(
                "GET",
                f"{self.base_url}/v2/query/video_generation/{task_id}",
                api_key=api_key,
                timeout=45,
            )
            task = result.get("task")
            if not isinstance(task, dict):
                raise ProviderError("MiniMax H3 返回了无法识别的任务状态。", code="invalid_task_response")

            status = str(task.get("status") or "").lower()
            if status == "succeeded":
                video_url = str((task.get("content") or {}).get("url") or "").strip()
                if not video_url:
                    raise ProviderError("MiniMax H3 已生成视频，但没有返回下载地址。", code="missing_video_url")
                return video_url
            if status in {"failed", "cancelled"}:
                error = task.get("error") or {}
                raw_message = str(error.get("message") or "").strip()
                logger.warning(
                    "MiniMax H3 任务失败：task_id=%s status=%s code=%s raw_message=%s",
                    task_id,
                    status,
                    error.get("code"),
                    raw_message,
                )
                raise ProviderError(
                    self._friendly_h3_task_error(status, raw_message),
                    code="generation_failed",
                    status_code=422,
                )
            self.sleep(10)
        raise ProviderError("MiniMax H3 生成时间过长，请稍后在厂家控制台查看任务。", code="generation_timeout", status_code=504)

    @staticmethod
    def _friendly_h3_task_error(status: str, raw_message: str) -> str:
        lower_message = raw_message.lower()
        if status == "cancelled":
            return "MiniMax H3 任务已取消，请重新生成。"
        if "sensitive" in lower_message or "1026" in lower_message:
            return "图片或动作描述可能触发厂家内容审核，请更换图片或动作后重试。"
        if "insufficient balance" in lower_message or "1008" in lower_message:
            return "余额不足：请前往MiniMax账户充值或购买视频额度后再试。"
        return "MiniMax H3 生成失败，请调整图片或动作后重试。"
