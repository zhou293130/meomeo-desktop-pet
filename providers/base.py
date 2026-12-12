from __future__ import annotations

import base64
import logging
import time
from abc import ABC, abstractmethod
from typing import Any

import requests

from .types import GenerationInput, ImageInput, ProviderError, extract_error_message


logger = logging.getLogger("meomeo.providers")


class BaseVideoProvider(ABC):
    provider_id = "base"

    def __init__(self, base_url: str, session: requests.Session | None = None):
        self.base_url = base_url.rstrip("/")
        self.session = session or requests.Session()

    @abstractmethod
    def generate(self, request: GenerationInput) -> str:
        """创建任务、轮询完成并返回厂家提供的视频下载地址。"""

    @staticmethod
    def image_to_data_url(image: ImageInput) -> str:
        mime = image.content_type.lower()
        if mime == "image/jpg":
            mime = "image/jpeg"
        encoded = base64.b64encode(image.data).decode("ascii")
        return f"data:{mime};base64,{encoded}"

    def request_json(self, method: str, url: str, *, api_key: str, **kwargs: Any) -> dict[str, Any]:
        headers = dict(kwargs.pop("headers", {}))
        headers.update({
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        })
        try:
            response = self.session.request(method, url, headers=headers, **kwargs)
        except requests.Timeout as exc:
            raise ProviderError("连接厂家超时，请稍后重试。", code="provider_timeout", status_code=504) from exc
        except requests.RequestException as exc:
            raise ProviderError("无法连接视频厂家，请检查网络后重试。", code="provider_unreachable", status_code=502) from exc
        except OSError as exc:
            # requests 在本机证书文件路径失效时会直接抛 OSError，而不是 RequestException。
            # 给普通用户明确的重启提示，避免只看到“内部错误、请查日志”。
            if "certificate" in str(exc).lower() or "cacert" in str(exc).lower():
                raise ProviderError(
                    "本地 HTTPS 证书路径已经失效，请关闭 MeoMeo桌宠后重新打开。",
                    code="local_certificate_unavailable",
                    status_code=503,
                ) from exc
            raise ProviderError("本地网络组件无法发起请求，请重新打开软件后再试。", code="local_network_error", status_code=503) from exc

        try:
            payload = response.json()
        except ValueError:
            payload = {}

        if response.status_code >= 400:
            message = extract_error_message(payload)
            logger.warning(
                "厂家返回 HTTP 错误：provider=%s status=%s raw_message=%s",
                self.provider_id,
                response.status_code,
                message,
            )
            if response.status_code == 401:
                message = "API Key 无效或没有权限，请到厂家控制台检查。"
            elif response.status_code == 402:
                account_name = "MiniMax" if self.provider_id == "minimax" else "当前厂家"
                message = f"余额不足：请前往{account_name}账户充值或购买视频额度后再试。"
            elif response.status_code == 429:
                message = "请求太频繁，厂家正在限流，请稍后重试。"
            raise ProviderError(message, code=f"provider_http_{response.status_code}", status_code=response.status_code)

        if not isinstance(payload, dict):
            raise ProviderError("厂家返回了无法识别的数据。", code="invalid_provider_response")

        # MiniMax 等厂家可能使用 HTTP 200 返回业务错误，不能把它误判成成功。
        base_resp = payload.get("base_resp")
        if isinstance(base_resp, dict):
            business_code = base_resp.get("status_code")
            if business_code not in (None, 0, "0"):
                message = str(base_resp.get("status_msg") or "厂家拒绝了本次请求。")
                lower_message = message.lower()
                logger.warning(
                    "厂家返回业务错误：provider=%s code=%s raw_message=%s",
                    self.provider_id,
                    business_code,
                    message,
                )
                if any(word in lower_message for word in ("login fail", "api secret key", "authorization", "unauthorized")):
                    message = "API Key 无效或没有视频生成权限，请到 MiniMax 控制台检查。"
                    status_code = 401
                elif any(word in lower_message for word in (
                    "insufficient balance",
                    "balance insufficient",
                    "insufficient quota",
                    "quota exceeded",
                    "余额不足",
                )):
                    account_name = "MiniMax" if self.provider_id == "minimax" else "当前厂家"
                    message = f"余额不足：请前往{account_name}账户充值或购买视频额度后再试。"
                    status_code = 402
                else:
                    status_code = 422
                raise ProviderError(message, code=f"provider_business_{business_code}", status_code=status_code)
        return payload

    @staticmethod
    def sleep(seconds: int) -> None:
        time.sleep(seconds)
