"""DFC Neo-Fatum Bridge 主动唤醒测试。"""

from __future__ import annotations

import asyncio

from plugins.dfc_neo_fatum_bridge.prompts.modules import build_proactive_context


def test_build_proactive_context_returns_text() -> None:
    """build_proactive_context 应返回非空文本。"""
    result = asyncio.run(
        build_proactive_context(
            silence_minutes=120,
            recent_activity="User: 在吗",
            scheduled_reason="预约理由",
        )
    )

    assert "120" in result or "2.0" in result
    assert "User: 在吗" in result
    assert "预约理由" in result


def test_build_proactive_context_empty_reason() -> None:
    """空 reason 不应导致模板渲染失败。"""
    result = asyncio.run(
        build_proactive_context(
            silence_minutes=30,
            recent_activity="",
            scheduled_reason="",
        )
    )

    assert "30" in result
    assert "（无近期活动记录）" in result
