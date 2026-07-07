"""DFC Neo-Fatum Bridge 状态模型与渲染测试。"""

from __future__ import annotations

import time

from plugins.dfc_neo_fatum_bridge.config import DFCNeoFatumBridgeConfig
from plugins.dfc_neo_fatum_bridge.domain.scene_state import SceneState
from plugins.dfc_neo_fatum_bridge.domain.session_state import NFCSession
from plugins.dfc_neo_fatum_bridge.mental_log import MentalLogEntry
from plugins.dfc_neo_fatum_bridge.models import NFCEventType, WaitingConfig
from plugins.dfc_neo_fatum_bridge.state_renderer import render_session_state


def test_session_round_trip_preserves_all_fields() -> None:
    """NFCSession 序列化后应保留全部字段（mood/activity/habits/scene/chain/summary）。"""

    session = NFCSession(stream_id="stream-1", platform="qq", user_id="user-1")
    session.set_waiting(
        WaitingConfig(
            expected_reaction="继续聊",
            max_wait_seconds=120,
            started_at=time.time(),
        )
    )
    session.set_scheduled_proactive(time.time() + 600, reason="稍后想起")
    session.record_mood("curious")
    session.record_mood("relaxed")
    session.add_habit("通常23点睡觉", "sleep")
    session.add_habit("周末喜欢打游戏", "hobby")
    session.record_activity_hour(time.time())
    session.scene_state = SceneState(
        certainty="weak",
        location_type="home",
        social_channel="qq",
    )
    session.mental_log.add(
        MentalLogEntry(
            event_type=NFCEventType.BOT_PLANNING,
            timestamp=time.time(),
            thought="有点在意这句话",
            actions=[{"type": "send_text", "content": "你好"}],
            mood="curious",
        )
    )
    session.history_summary = "昨天聊了天气"
    session.chain_payloads = [
        {"role": "user", "text": "在吗", "ts": time.time()}
    ]

    serialized = session.to_dict()
    loaded = NFCSession.from_dict(serialized, max_entries=10)

    assert loaded.stream_id == "stream-1"
    assert loaded.user_id == "user-1"
    assert loaded.scheduled_proactive_reason == "稍后想起"
    assert len(loaded.mood_history) == 2
    assert loaded.mood_history[0]["mood"] == "curious"
    assert len(loaded.user_habits) == 2
    assert loaded.user_habits[0]["habit_text"] == "通常23点睡觉"
    assert loaded.scene_state.certainty == "weak"
    assert loaded.scene_state.location_type == "home"
    assert loaded.history_summary == "昨天聊了天气"
    assert len(loaded.chain_payloads) == 1
    assert loaded.mental_log.entries[0].thought == "有点在意这句话"


def test_render_session_state_contains_runtime_facts() -> None:
    """状态渲染应输出运行时事实块。"""

    config = DFCNeoFatumBridgeConfig()
    session = NFCSession(stream_id="stream-1")
    session.set_waiting(
        WaitingConfig(
            expected_reaction="对方补充说明",
            max_wait_seconds=120,
            started_at=time.time(),
        )
    )
    session.record_mood("curious")
    session.add_habit("工作日9点上班", "work")
    session.mental_log.add(
        MentalLogEntry(
            event_type=NFCEventType.BOT_PLANNING,
            timestamp=time.time(),
            thought="我觉得刚才的话题还没结束",
        )
    )

    rendered = render_session_state(session, config)

    assert "# 私聊运行状态" in rendered
    assert "当前正在等待对方回复" in rendered
    assert "对方补充说明" in rendered
    assert "心情走向" in rendered
    assert "curious" in rendered
    assert "用户习惯观察" in rendered
    assert "工作日9点上班" in rendered
    assert "近期心理活动记录" in rendered
    assert "我觉得刚才的话题还没结束" in rendered


def test_wait_timeout_stages_mapping() -> None:
    """验证连续超时次数到三阶段的映射逻辑。"""
    config = DFCNeoFatumBridgeConfig()
    wait_cfg = config.wait

    wait_cfg.max_consecutive_timeouts = 3
    assert wait_cfg.get_timeout_stage(1) == 1
    assert wait_cfg.get_timeout_stage(2) == 2
    assert wait_cfg.get_timeout_stage(3) == 3
    assert wait_cfg.get_timeout_stage(4) == 3

    wait_cfg.max_consecutive_timeouts = 5
    assert wait_cfg.get_timeout_stage(1) == 1
    assert wait_cfg.get_timeout_stage(2) == 2
    assert wait_cfg.get_timeout_stage(3) == 2
    assert wait_cfg.get_timeout_stage(5) == 3


def test_render_contains_timeout_stage_prompts() -> None:
    """验证状态渲染中包含正确的阶段引导提示。"""
    config = DFCNeoFatumBridgeConfig()
    session = NFCSession(stream_id="stream-stage")

    session.consecutive_timeout_count = 1
    rendered = render_session_state(session, config)
    assert "当前处于等待第 1 阶段" in rendered
    assert config.wait.timeout_stage_1_prompt in rendered

    session.consecutive_timeout_count = 2
    rendered = render_session_state(session, config)
    assert "当前处于等待第 2 阶段" in rendered

    session.consecutive_timeout_count = 3
    rendered = render_session_state(session, config)
    assert "当前处于等待第 3 阶段" in rendered


def test_activity_hours_tracking() -> None:
    """验证用户活跃时段统计。"""
    session = NFCSession(stream_id="stream-1")
    ts = time.time()
    session.record_activity_hour(ts)
    session.record_activity_hour(ts)
    session.record_activity_hour(ts)

    assert len(session.activity_hours) == 1
    hour = str(time.localtime(ts).tm_hour)
    assert session.activity_hours[hour] == 3
    assert hour in [str(h) for h in session.get_active_hours(top_n=5)]


def test_mood_dominant() -> None:
    """验证主导情绪提取。"""
    session = NFCSession(stream_id="stream-1")
    for mood in ["curious", "curious", "relaxed", "anxious", "curious"]:
        session.record_mood(mood)

    assert session.get_dominant_mood(recent_n=5) == "curious"
