from __future__ import annotations

from copy import deepcopy
from typing import Any

from .types import ProviderError


# 展示名称与真实 API Model ID 分离。新增厂家时只需增加目录项和适配器。
_CATALOG: list[dict[str, Any]] = [
    {
        "id": "minimax",
        "name_zh": "MiniMax",
        "name_en": "MiniMax",
        "base_url": "https://api.minimaxi.com",
        "key_tutorial_url": "https://platform.minimaxi.com/docs/guides/quickstart-preparation",
        "key_console_url": "https://platform.minimaxi.com/user-center/basic-information/interface-key",
        "key_help_url": "https://platform.minimaxi.com/user-center/basic-information/interface-key",
        "models": [
            {
                "id": "minimax-h3",
                "api_model": "MiniMax-H3",
                "name_zh": "MiniMax H3（最新·推荐）",
                "name_en": "MiniMax H3 (Latest · Recommended)",
                "enabled": True,
                "badge": "NEW",
                # UI 只展示经过桌宠场景筛选的档位；服务端也会再次校验，
                # 防止手工构造请求传入厂家不支持的参数。
                "duration_options": [5, 10, 15],
                "default_duration": 5,
                "resolution_options": ["768P", "2K"],
                "default_resolution": "768P",
            }
        ],
    },
    {
        "id": "volcengine",
        "name_zh": "火山方舟",
        "name_en": "Volcengine Ark",
        "base_url": "https://ark.cn-beijing.volces.com",
        "key_tutorial_url": "https://www.volcengine.com/docs/82379/1795150",
        "key_console_url": "https://console.volcengine.com/ark/region:ark+cn-beijing/apikey",
        "key_help_url": "https://console.volcengine.com/ark/region:ark+cn-beijing/apikey",
        "models": [
            {
                "id": "seedance-2.5",
                "api_model": "doubao-seedance-2-5-260628",
                "name_zh": "Seedance 2.5（最新·推荐）",
                "name_en": "Seedance 2.5 (Latest · Recommended)",
                "enabled": True,
                "badge": "NEW",
                # 火山两条既有入口保持原参数，避免未经验证地放开厂家参数。
                "duration_options": [5],
                "default_duration": 5,
                "resolution_options": ["720p"],
                "default_resolution": "720p",
            },
            {
                "id": "seedance-2.0",
                "api_model": "doubao-seedance-2-0-260128",
                "name_zh": "Seedance 2.0（稳定版）",
                "name_en": "Seedance 2.0 (Stable)",
                "enabled": True,
                "badge": "",
                "duration_options": [5],
                "default_duration": 5,
                "resolution_options": ["720p"],
                "default_resolution": "720p",
            },
        ],
    },
]


def get_catalog() -> list[dict[str, Any]]:
    return deepcopy(_CATALOG)


def get_provider(provider_id: str) -> dict[str, Any]:
    for provider in _CATALOG:
        if provider["id"] == provider_id:
            return deepcopy(provider)
    raise ProviderError("暂不支持这个视频厂家，请重新选择。", code="unknown_provider", status_code=400)


def get_model(provider_id: str, model_id: str) -> dict[str, Any]:
    provider = get_provider(provider_id)
    for model in provider["models"]:
        if model["id"] == model_id:
            if not model.get("enabled"):
                reason = model.get("reason_zh") or "该模型暂未开放调用。"
                raise ProviderError(reason, code="model_not_available", status_code=409)
            return model
    raise ProviderError("这个厂家没有所选模型，请重新选择。", code="unknown_model", status_code=400)
