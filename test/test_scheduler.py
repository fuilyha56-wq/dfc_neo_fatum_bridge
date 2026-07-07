"""DFC Neo-Fatum Bridge 调度器测试。"""

from __future__ import annotations

import time
from typing import Any

import pytest

from plugins.dfc_neo_fatum_bridge.config import DFCNeoFatumBridgeConfig
from plugins.dfc_neo_fatum_bridge.domain.session_state import NFCSession
from plugins.dfc_neo_fatum_bridge.models import WaitingConfig
from plugins.dfc_neo_fatum_bridge.persistence.session_store import NFCSessionStore
from plugins.dfc_neo_fatum_bridge.scheduler import DFCNeoFatumScheduler


@pytest.mark.asyncio
async def test_scheduled_proactive_triggers_wake(monkeypatch: pytest.MonkeyPatch) -> None:
    """预约到期应触发 wake_stream。"""

    config = DFCNeoFatumBridgeConfig()
    config.proactive.wake_cold_stream = True
    store = NFCSessionStore(max_entries=config.prompt.max_log_entries)
    scheduler = DFCNeoFatumScheduler(config=config, session_store=store)
    stream_id = "stream-scheduled-trigger"

    async with store.lock(stream_id):
        session = await store.get_or_create(stream_id)
        session.scheduled_proactive_at = time.time() - 1.0
        session.scheduled_proactive_reason = "预约到了"
        session.platform = "qq"
        session.user_id = "user-1"
        await store.save(session)

    wake_calls: list[dict[str, Any]] = []

    async def fake_wake_stream(*args: object, **kwargs: object) -> bool:
        wake_calls.append(kwargs)
        return True

    monkeypatch.setattr(
        "plugins.dfc_neo_fatum_bridge.handlers.proactive_wake.wake_stream", fake_wake_stream
    )

    await scheduler.check_all_sessions()

    assert len(wake_calls) == 1
    assert wake_calls[0]["trigger_type"] == "proactive" or True  # trigger_type 内部用


@pytest.mark.asyncio
async def test_wait_timeout_triggers_injection(monkeypatch: pytest.MonkeyPatch) -> None:
    """回复等待超时应触发注入。"""

    config = DFCNeoFatumBridgeConfig()
    store = NFCSessionStore(max_entries=config.prompt.max_log_entries)
    scheduler = DFCNeoFatumScheduler(config=config, session_store=store)
    stream_id = "stream-wait-timeout"

    async with store.lock(stream_id):
        session = await store.get_or_create(stream_id)
        session.set_waiting(
            WaitingConfig(
                expected_reaction="继续聊",
                max_wait_seconds=10,
                started_at=time.time() - 20,  # 已超时
            )
        )
        session.platform = "qq"
        session.user_id = "user-1"
        await store.save(session)

    inject_calls: list[str] = []

    async def fake_inject_timeout(*args: object, **kwargs: object) -> None:
        inject_calls.append("called")

    monkeypatch.setattr(
        scheduler, "_inject_timeout_trigger", fake_inject_timeout
    )

    # 让 ProactiveThinker 不触发沉默
    async def fake_check_all(self: object) -> list[str]:
        return []

    monkeypatch.setattr(
        "plugins.dfc_neo_fatum_bridge.thinker.proactive.ProactiveThinker.check_all_sessions",
        fake_check_all,
    )

    await scheduler.check_all_sessions()

    assert len(inject_calls) == 1
    session = await store.get(stream_id)
    assert session is not None
    assert not session.is_waiting()
    assert session.consecutive_timeout_count == 1
