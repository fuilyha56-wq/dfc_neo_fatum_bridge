"""DFC Neo-Fatum Bridge 消息观察器测试。"""

from __future__ import annotations

import time

import pytest

from plugins.dfc_neo_fatum_bridge.config import DFCNeoFatumBridgeConfig
from plugins.dfc_neo_fatum_bridge.handlers.message_observer import DFCNeoFatumMessageObserver
from plugins.dfc_neo_fatum_bridge.plugin import DFCNeoFatumBridgePlugin
from plugins.dfc_neo_fatum_bridge.models import WaitingConfig
from src.app.plugin_system.api.event_api import EventDecision
from src.app.plugin_system.types import ChatType, EventType, Message


@pytest.mark.asyncio
async def test_message_received_clears_waiting() -> None:
    """用户新消息到达后应清理回复等待。"""

    plugin = DFCNeoFatumBridgePlugin(config=DFCNeoFatumBridgeConfig())
    store = plugin.session_store
    stream_id = "stream-observer-clear-wait"
    async with store.lock(stream_id):
        session = await store.get_or_create(stream_id)
        session.set_waiting(
            WaitingConfig(
                expected_reaction="继续回复",
                max_wait_seconds=120,
                started_at=time.time(),
            )
        )
        await store.save(session)

    handler = DFCNeoFatumMessageObserver(plugin=plugin)
    message = Message(
        message_id="msg-observer-clear-wait",
        time=time.time(),
        content="我来了",
        processed_plain_text="我来了",
        sender_id="user-1",
        sender_name="User",
        platform="qq",
        chat_type="private",
        stream_id=stream_id,
    )
    message.chat_type = ChatType.PRIVATE  # type: ignore[assignment]

    decision, _ = await handler.execute(EventType.ON_MESSAGE_RECEIVED, {"message": message})

    assert decision is EventDecision.SUCCESS
    session = await store.get(stream_id)
    assert session is not None
    assert not session.is_waiting()
    assert session.last_user_message_at is not None
    assert len(session.mental_log) >= 1


@pytest.mark.asyncio
async def test_message_sent_records_bot_planning() -> None:
    """Bot 消息发送应记录到 mental_log。"""

    plugin = DFCNeoFatumBridgePlugin(config=DFCNeoFatumBridgeConfig())
    stream_id = "stream-observer-bot-sent"
    handler = DFCNeoFatumMessageObserver(plugin=plugin)

    message = Message(
        message_id="msg-bot-sent",
        time=time.time(),
        content="你好呀",
        processed_plain_text="你好呀",
        sender_id="bot",
        sender_name="Bot",
        platform="qq",
        chat_type="private",
        stream_id=stream_id,
    )
    message.chat_type = ChatType.PRIVATE  # type: ignore[assignment]

    decision, _ = await handler.execute(EventType.ON_MESSAGE_SENT, {"message": message})

    assert decision is EventDecision.SUCCESS
    session = await plugin.session_store.get(stream_id)
    assert session is not None
    assert len(session.mental_log) >= 1
    last_entry = session.mental_log.entries[-1]
    assert last_entry.event_type.value == "bot_planning"


@pytest.mark.asyncio
async def test_group_chat_skipped_when_private_only() -> None:
    """private_only=true 时群聊消息不应处理。"""

    config = DFCNeoFatumBridgeConfig()
    config.plugin.private_only = True
    plugin = DFCNeoFatumBridgePlugin(config=config)
    handler = DFCNeoFatumMessageObserver(plugin=plugin)

    message = Message(
        message_id="msg-group",
        time=time.time(),
        content="群消息",
        processed_plain_text="群消息",
        sender_id="user-1",
        sender_name="User",
        platform="qq",
        chat_type="group",
        stream_id="stream-group",
    )

    decision, _ = await handler.execute(
        EventType.ON_MESSAGE_RECEIVED, {"message": message}
    )

    assert decision is EventDecision.SUCCESS
    session = await plugin.session_store.get("stream-group")
    # 群聊不应创建 session
    assert session is None or len(session.mental_log) == 0
