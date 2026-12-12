from __future__ import annotations

import requests

from .base import BaseVideoProvider
from .catalog import get_provider
from .minimax import MiniMaxProvider
from .types import ProviderError
from .volcengine import VolcengineProvider


def create_provider(provider_id: str, session: requests.Session | None = None) -> BaseVideoProvider:
    provider = get_provider(provider_id)
    if provider_id == "minimax":
        return MiniMaxProvider(provider["base_url"], session=session)
    if provider_id == "volcengine":
        return VolcengineProvider(provider["base_url"], session=session)
    raise ProviderError("暂不支持这个视频厂家。", code="unknown_provider", status_code=400)
