from __future__ import annotations

from dataclasses import dataclass
from typing import Any


class ProviderError(RuntimeError):
    """可直接显示给普通用户的厂家调用错误。"""

    def __init__(self, message: str, *, code: str = "provider_error", status_code: int = 502):
        super().__init__(message)
        self.code = code
        self.status_code = status_code


@dataclass(frozen=True)
class ImageInput:
    filename: str
    content_type: str
    data: bytes


@dataclass(frozen=True)
class GenerationInput:
    api_key: str
    model_id: str
    prompt: str
    images: tuple[ImageInput, ...]
    duration: int = 5
    resolution: str = "768P"
    ratio: str = "1:1"
    generate_audio: bool = False


def extract_error_message(payload: Any) -> str:
    """兼容常见厂家错误结构，避免把整段 JSON 扔给小白用户。"""
    if not isinstance(payload, dict):
        return "厂家没有返回可读的错误信息"

    error = payload.get("error")
    if isinstance(error, dict):
        return str(error.get("message") or error.get("code") or "厂家请求失败")
    if isinstance(error, str):
        return error

    base_resp = payload.get("base_resp")
    if isinstance(base_resp, dict) and base_resp.get("status_msg"):
        return str(base_resp["status_msg"])

    return str(payload.get("message") or payload.get("msg") or payload.get("detail") or "厂家请求失败")
