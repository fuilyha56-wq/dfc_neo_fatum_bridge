"""DFC Neo-Fatum Bridge Prompt 注入处理器测试。"""

from __future__ import annotations

import pytest

from plugins.dfc_neo_fatum_bridge.config import DFCNeoFatumBridgeConfig
from plugins.dfc_neo_fatum_bridge.domain.session_state import NFCSession
from plugins.dfc_neo_fatum_bridge.handlers.prompt_state_injector import (
    DFCNeoFatumPromptStateInjector,
)
from plugins.dfc_neo_fatum_bridge.mental_log import MentalLogEntry
from plugins.dfc_neo_fatum_bridge.models import NFCEventType
from plugins.dfc_neo_fatum_bridge.plugin import DFCNeoFatumBridgePlugin
from src.app.plugin_system.api.event_api import EventDecision


@pytest.mark.asyncio
async def test_prompt_injector_appends_extra_for_private_stream(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Prompt 注入器应向 private DFC prompt 的 values.extra 追加状态。"""

    async def fake_get_stream_info(_stream_id: str) -> dict[str, str]:
        return {"chat_type": "private", "platform": "qq"}

    monkeypatch.setattr(
        "plugins.dfc_neo_fatum_bridge.handlers.prompt_state_injector.get_stream_info",
        fake_get_stream_info,
    )

    config = DFCNeoFatumBridgeConfig()
    plugin = DFCNeoFatumBridgePlugin(config=config)
    store = plugin.session_store
    stream_id = "stream-prompt"
    async with store.lock(stream_id):
        session = await store.get_or_create(stream_id)
        session.mental_log.add(
            MentalLogEntry(
                event_type=NFCEventType.BOT_PLANNING,
                timestamp=__import__("time").time(),
                thought="刚才有点犹豫",
            )
        )
        await store.save(session)

    handler = DFCNeoFatumPromptStateInjector(plugin=plugin)
    params = {
        "name": "default_chatter_user_prompt",
        "values": {"stream_id": stream_id, "extra": "已有额外信息"},
    }

    decision, next_params = await handler.execute("on_prompt_build", params)

    assert decision is EventDecision.SUCCESS
    assert next_params is params
    extra = next_params["values"]["extra"]
    assert "已有额外信息" in extra
    assert "# 私聊运行状态" in extra
    assert "刚才有点犹豫" in extra


@pytest.mark.asyncio
async def test_prompt_injector_skips_group_stream(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """private_only 开启时群聊流不应注入状态。"""

    async def fake_get_stream_info(_stream_id: str) -> dict[str, str]:
        return {"chat_type": "group", "platform": "qq"}

    monkeypatch.setattr(
        "plugins.dfc_neo_fatum_bridge.handlers.prompt_state_injector.get_stream_info",
        fake_get_stream_info,
    )

    plugin = DFCNeoFatumBridgePlugin(config=DFCNeoFatumBridgeConfig())
    handler = DFCNeoFatumPromptStateInjector(plugin=plugin)
    params = {
        "name": "default_chatter_user_prompt",
        "values": {"stream_id": "stream-group", "extra": "原始"},
    }

    decision, next_params = await handler.execute("on_prompt_build", params)

    assert decision is EventDecision.SUCCESS
    assert next_params["values"]["extra"] == "原始"


@pytest.mark.asyncio
async def test_prompt_injector_skips_wrong_prompt_name() -> None:
    """非目标 prompt 名不应注入。"""

    plugin = DFCNeoFatumBridgePlugin(config=DFCNeoFatumBridgeConfig())
    handler = DFCNeoFatumPromptStateInjector(plugin=plugin)
    params = {
        "name": "other_prompt",
        "values": {"stream_id": "stream-x", "extra": "原始"},
    }

    decision, next_params = await handler.execute("on_prompt_build", params)

    assert decision is EventDecision.SUCCESS
    assert next_params["values"]["extra"] == "原始"
