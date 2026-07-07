"""DFC Neo-Fatum Bridge Action 与插件组件测试。"""

from __future__ import annotations

from typing import cast
from uuid import uuid4

import pytest

from plugins.dfc_neo_fatum_bridge.actions.query_activity_pattern import (
    QueryActivityPatternAction,
)
from plugins.dfc_neo_fatum_bridge.actions.query_habits import QueryHabitsAction
from plugins.dfc_neo_fatum_bridge.actions.record_habit import RecordHabitAction
from plugins.dfc_neo_fatum_bridge.actions.schedule_proactive import (
    ScheduleProactiveAction,
)
from plugins.dfc_neo_fatum_bridge.actions.set_reply_wait import SetReplyWaitAction
from plugins.dfc_neo_fatum_bridge.config import DFCNeoFatumBridgeConfig
from plugins.dfc_neo_fatum_bridge.handlers.message_observer import DFCNeoFatumMessageObserver
from plugins.dfc_neo_fatum_bridge.handlers.prompt_state_injector import (
    DFCNeoFatumPromptStateInjector,
)
from plugins.dfc_neo_fatum_bridge.plugin import DFCNeoFatumBridgePlugin
from plugins.dfc_neo_fatum_bridge.services.state_service import DFCNeoFatumStateService
from src.app.plugin_system.types import ChatType
from src.core.models.stream import ChatStream


def test_plugin_components_match_manifest_enabled_components() -> None:
    """插件启用时应暴露 manifest 中声明的组件。"""
    plugin = DFCNeoFatumBridgePlugin(config=DFCNeoFatumBridgeConfig())

    assert plugin.get_components() == [
        SetReplyWaitAction,
        ScheduleProactiveAction,
        RecordHabitAction,
        QueryHabitsAction,
        QueryActivityPatternAction,
        DFCNeoFatumPromptStateInjector,
        DFCNeoFatumMessageObserver,
        DFCNeoFatumStateService,
    ]


def test_plugin_components_empty_when_disabled() -> None:
    """插件禁用时不应暴露组件。"""
    config = DFCNeoFatumBridgeConfig()
    config.plugin.enabled = False
    plugin = DFCNeoFatumBridgePlugin(config=config)

    assert plugin.get_components() == []


def test_bridge_actions_are_private_only() -> None:
    """Bridge Actions 应只在私聊中暴露。"""
    assert SetReplyWaitAction.chat_type is ChatType.PRIVATE
    assert ScheduleProactiveAction.chat_type is ChatType.PRIVATE


@pytest.mark.asyncio
async def test_bridge_actions_go_activate_rejects_group_chat() -> None:
    """群聊中 go_activate 应返回 False。"""
    plugin = DFCNeoFatumBridgePlugin(config=DFCNeoFatumBridgeConfig())
    group_stream = ChatStream(stream_id="stream-group", platform="qq", chat_type="group")

    wait_action = SetReplyWaitAction(chat_stream=group_stream, plugin=plugin)
    schedule_action = ScheduleProactiveAction(chat_stream=group_stream, plugin=plugin)

    assert await wait_action.go_activate() is False
    assert await schedule_action.go_activate() is False


@pytest.mark.asyncio
async def test_bridge_actions_go_activate_accepts_private_chat() -> None:
    """私聊中 go_activate 应返回 True。"""
    plugin = DFCNeoFatumBridgePlugin(config=DFCNeoFatumBridgeConfig())
    private_stream = ChatStream(
        stream_id="stream-private", platform="qq", chat_type="private"
    )

    wait_action = SetReplyWaitAction(chat_stream=private_stream, plugin=plugin)
    schedule_action = ScheduleProactiveAction(chat_stream=private_stream, plugin=plugin)

    assert await wait_action.go_activate() is True
    assert await schedule_action.go_activate() is True


@pytest.mark.asyncio
async def test_set_reply_wait_writes_mood_and_waiting() -> None:
    """set_reply_wait 应同时写入 mood_history 与 waiting_config。"""
    plugin = cast(DFCNeoFatumBridgePlugin, DFCNeoFatumBridgePlugin(config=DFCNeoFatumBridgeConfig()))
    stream_id = f"stream-wait-{uuid4().hex}"
    chat_stream = ChatStream(stream_id=stream_id, platform="qq", chat_type="private")

    action = SetReplyWaitAction(chat_stream=chat_stream, plugin=plugin)
    success, result = await action.execute(
        seconds=120,
        thought="我有点在意，想看看对方会不会继续解释。",
        mood="curious",
        reason="等回答",
        expected_reaction="继续聊",
    )

    assert success is True
    assert "已设置回复等待" in result

    store = plugin.session_store
    session = await store.get(stream_id)
    assert session is not None
    assert session.is_waiting()
    assert session.waiting_config.expected_reaction == "继续聊"
    assert len(session.mood_history) == 1
    assert session.mood_history[0]["mood"] == "curious"


@pytest.mark.asyncio
async def test_set_reply_wait_rejected_at_limit() -> None:
    """验证达到连续超时上限后拒绝设置新的回复等待。"""
    config = DFCNeoFatumBridgeConfig()
    config.wait.max_consecutive_timeouts = 3
    plugin = cast(DFCNeoFatumBridgePlugin, DFCNeoFatumBridgePlugin(config=config))
    stream_id = f"stream-limit-{uuid4().hex}"
    chat_stream = ChatStream(stream_id=stream_id, platform="qq", chat_type="private")

    action = SetReplyWaitAction(chat_stream=chat_stream, plugin=plugin)

    store = plugin.session_store
    async with store.lock(stream_id):
        session = await store.get_or_create(stream_id)
        session.consecutive_timeout_count = 3
        await store.save(session)

    success, result = await action.execute(
        seconds=30,
        thought="我想再等等",
        mood="anxious",
    )

    assert success is False
    assert "已达到连续回复等待上限" in result


@pytest.mark.asyncio
async def test_schedule_proactive_action_returns_status() -> None:
    """schedule_proactive 应返回预约状态字符串。"""
    plugin = cast(DFCNeoFatumBridgePlugin, DFCNeoFatumBridgePlugin(config=DFCNeoFatumBridgeConfig()))
    stream_id = f"stream-sched-{uuid4().hex}"
    chat_stream = ChatStream(stream_id=stream_id, platform="qq", chat_type="private")

    action = ScheduleProactiveAction(chat_stream=chat_stream, plugin=plugin)
    success, result = await action.execute(delay_minutes=60, reason="一分钟后想起")

    assert success is True
    assert "已预约" in result

    store = plugin.session_store
    session = await store.get(stream_id)
    assert session is not None
    assert session.scheduled_proactive_at is not None
    assert session.scheduled_proactive_reason == "一分钟后想起"


@pytest.mark.asyncio
async def test_record_and_query_habits() -> None:
    """record_habit + query_habits 应能持久化与查询。"""
    plugin = cast(DFCNeoFatumBridgePlugin, DFCNeoFatumBridgePlugin(config=DFCNeoFatumBridgeConfig()))
    stream_id = f"stream-habit-{uuid4().hex}"
    chat_stream = ChatStream(stream_id=stream_id, platform="qq", chat_type="private")

    record_action = RecordHabitAction(chat_stream=chat_stream, plugin=plugin)
    query_action = QueryHabitsAction(chat_stream=chat_stream, plugin=plugin)

    success, _ = await record_action.execute(
        habit_text="通常23点睡觉",
        category="sleep",
    )
    assert success is True

    success, result = await query_action.execute(category="sleep")
    assert success is True
    assert "通常23点睡觉" in result
    assert "[sleep]" in result


@pytest.mark.asyncio
async def test_schedule_proactive_cancel() -> None:
    """delay_minutes=0 应取消预约。"""
    plugin = cast(DFCNeoFatumBridgePlugin, DFCNeoFatumBridgePlugin(config=DFCNeoFatumBridgeConfig()))
    stream_id = f"stream-cancel-{uuid4().hex}"
    chat_stream = ChatStream(stream_id=stream_id, platform="qq", chat_type="private")

    action = ScheduleProactiveAction(chat_stream=chat_stream, plugin=plugin)

    await action.execute(delay_minutes=60, reason="预约测试")
    success, result = await action.execute(delay_minutes=0)

    assert success is True
    assert "取消" in result

    store = plugin.session_store
    session = await store.get(stream_id)
    assert session is not None
    assert session.scheduled_proactive_at is None
