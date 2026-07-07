"""DFC Neo-Fatum Bridge 运行时状态渲染。

把 NFCSession 转换为可追加到 DFC user prompt 的状态文本块。
渲染顺序设计为：稳定字段在前（prefix cache 友好），动态字段在后。
"""

from __future__ import annotations

import time
from datetime import datetime

from .config import DFCNeoFatumBridgeConfig
from .domain.session_state import NFCSession
from .mental_log import MentalLogEntry
from .models import NFCEventType


def render_session_state(session: NFCSession, config: DFCNeoFatumBridgeConfig) -> str:
    """渲染可注入 DFC Prompt 的私聊运行状态。

    Args:
        session: 当前流状态。
        config: 插件配置。

    Returns:
        状态文本；没有可注入内容时返回空字符串。
    """
    now = time.time()
    prompt_config = config.state_prompt
    lines: list[str] = [
        prompt_config.title,
        prompt_config.intro,
        "",
        prompt_config.current_state_title,
        prompt_config.private_chat_line,
    ]

    # ── 时间与等待状态 ────────────────────────────────
    if session.last_user_message_at is not None:
        lines.append(
            f"- 最近一次用户消息距今 {_format_delta(now - session.last_user_message_at)}。"
        )
    # 从 mental_log 取最近一次 bot_planning 时间作为"最近一次你发送消息"
    last_bot_planning = session.mental_log.get_last_by_type(NFCEventType.BOT_PLANNING)
    if last_bot_planning is not None:
        lines.append(
            f"- 最近一次你发送消息距今 {_format_delta(now - last_bot_planning.timestamp)}。"
        )

    if session.is_waiting():
        remaining = session.waiting_config.max_wait_seconds - session.waiting_config.get_elapsed_seconds()
        if remaining > 0:
            lines.append(
                f"- 当前正在等待对方回复，剩余 {_format_delta(remaining)}。"
            )
        else:
            lines.append("- 上一次回复等待已经超时。")
        if session.waiting_config.expected_reaction:
            lines.append(f"- 期待对方反应：{session.waiting_config.expected_reaction}")
    else:
        lines.append("- 当前没有登记中的回复等待。")

    # ── 超时阶段提示 ────────────────────────────────
    if session.consecutive_timeout_count > 0:
        max_count = config.wait.max_consecutive_timeouts
        stage_num = config.wait.get_timeout_stage(session.consecutive_timeout_count)
        lines.append(
            f"- 连续回复等待超时次数：{session.consecutive_timeout_count}/{max_count}。"
        )
        lines.append(f"- 当前处于等待第 {stage_num} 阶段。")
        stage_prompt = config.wait.get_timeout_stage_prompt(
            session.consecutive_timeout_count
        ).strip()
        if stage_prompt:
            lines.append(f"- 阶段引导提示：{stage_prompt}")

    # ── 预约状态 ────────────────────────────────
    if session.scheduled_proactive_at is not None:
        if session.scheduled_proactive_at > now:
            lines.append(
                f"- 已预约下一次主动思考：{_format_time(session.scheduled_proactive_at)}。"
            )
        else:
            lines.append("- 已存在到期的主动思考预约。")
        if session.scheduled_proactive_reason:
            lines.append(f"- 预约理由：{session.scheduled_proactive_reason}")
    else:
        lines.append("- 当前没有预约中的主动思考。")

    # ── 触发原因 ────────────────────────────────
    last_proactive = session.mental_log.get_last_by_type(NFCEventType.PROACTIVE_TRIGGER)
    last_timeout = session.mental_log.get_last_by_type(NFCEventType.WAIT_TIMEOUT)
    # 取最近的一个
    trigger_entry = None
    if last_proactive is not None and last_timeout is not None:
        trigger_entry = (
            last_proactive
            if last_proactive.timestamp >= last_timeout.timestamp
            else last_timeout
        )
    elif last_proactive is not None:
        trigger_entry = last_proactive
    elif last_timeout is not None:
        trigger_entry = last_timeout

    if trigger_entry is not None:
        lines.extend(["", prompt_config.trigger_title])
        lines.append(f"- 触发时间：{_format_time(trigger_entry.timestamp)}")
        lines.append(f"- 触发类型：{trigger_entry.event_type.value}")
        if trigger_entry.content:
            lines.append(f"- 触发原因：{trigger_entry.content}")
        if trigger_entry.event_type == NFCEventType.WAIT_TIMEOUT:
            lines.append(
                f"- 已等待：{_format_delta(trigger_entry.elapsed_seconds)}"
            )

    # ── 心情走向 ────────────────────────────────
    mood_summary = session.get_mood_summary(recent_n=10)
    if mood_summary:
        lines.extend(["", prompt_config.mood_title])
        lines.append(f"- 最近心情轨迹：{mood_summary}")
        dominant = session.get_dominant_mood(recent_n=5)
        if dominant:
            lines.append(f"- 主导情绪：{dominant}")

    # ── 用户活跃时段 ────────────────────────────────
    active_hours = session.get_active_hours(top_n=5)
    if active_hours:
        lines.extend(["", prompt_config.activity_title])
        hours_str = ", ".join(f"{h}时" for h in active_hours)
        lines.append(f"- 用户最活跃的时段：{hours_str}")
        if session.is_user_typically_active_now():
            lines.append("- 当前处于用户典型活跃时段。")
        else:
            lines.append("- 当前非用户典型活跃时段，主动联系可能不太合适。")

    # ── 用户习惯观察 ────────────────────────────────
    habits = session.user_habits[-5:] if session.user_habits else []
    if habits:
        lines.extend(["", prompt_config.habits_title])
        for habit in habits:
            cat = habit.get("category", "")
            cat_prefix = f"[{cat}] " if cat else ""
            text = habit.get("habit_text", "")
            lines.append(f"- {cat_prefix}{text}")

    # ── 场景感知 ────────────────────────────────
    if session.scene_state.certainty != "unknown":
        lines.extend(["", prompt_config.scene_title])
        lines.append(f"- 场景确定性：{session.scene_state.certainty}")
        if session.scene_state.location_type != "unknown":
            lines.append(f"- 位置类型：{session.scene_state.location_type}")
        if session.scene_state.social_channel:
            lines.append(f"- 社交通道：{session.scene_state.social_channel}")
        for evidence in session.scene_state.evidence[-3:]:
            lines.append(f"- 证据：{evidence.content}")

    # ── 近期心理活动记录 ────────────────────────────────
    recent_entries = _recent_entries(session, config)
    if recent_entries:
        lines.extend(["", prompt_config.mental_log_title])
        for entry in recent_entries:
            lines.append(
                f"- [{_format_time(entry.timestamp)}] {_entry_summary(entry, config)}"
            )

    # ── 近期记忆摘要 ────────────────────────────────
    if session.history_summary:
        lines.extend(["", "## 近期记忆摘要"])
        lines.append(session.history_summary)

    return "\n".join(lines).strip()


def _recent_entries(
    session: NFCSession, config: DFCNeoFatumBridgeConfig
) -> list[MentalLogEntry]:
    """获取需要注入的近期心理活动。"""
    count = max(0, int(config.prompt.inject_recent_entries))
    if count <= 0:
        return []
    return session.mental_log.get_recent(count)


def _entry_summary(entry: MentalLogEntry, config: DFCNeoFatumBridgeConfig) -> str:
    """格式化单条 mental_log 条目。"""
    event = entry.event_type
    max_chars = config.prompt.max_entry_chars

    if event == NFCEventType.USER_MESSAGE:
        name = entry.user_name or "用户"
        text = _truncate(f"{name}说：{entry.content}", max_chars)
        return f"user_message: {text}"

    if event == NFCEventType.BOT_PLANNING:
        parts = []
        if entry.thought:
            parts.append(f"thought={_truncate(entry.thought, max_chars)}")
        if entry.actions:
            action_desc = ", ".join(a.get("type", "unknown") for a in entry.actions)
            parts.append(f"actions={action_desc}")
        if entry.mood:
            parts.append(f"mood={entry.mood}")
        return f"bot_planning: {' | '.join(parts)}" if parts else "bot_planning"

    if event == NFCEventType.WAITING_START:
        return f"waiting_start: 等待 {entry.max_wait_seconds:.0f}s"

    if event == NFCEventType.WAITING_UPDATE:
        return f"waiting_update: {_truncate(entry.content, max_chars)}"

    if event == NFCEventType.WAIT_TIMEOUT:
        return f"wait_timeout: 已等待 {entry.elapsed_seconds:.0f}s"

    if event == NFCEventType.PROACTIVE_TRIGGER:
        return f"proactive: {_truncate(entry.content, max_chars)}"

    if event == NFCEventType.USER_INTERRUPTED:
        return f"interrupted: {_truncate(entry.content, max_chars)}"

    return f"{event}: {_truncate(entry.content, max_chars)}"


def _format_delta(seconds: float) -> str:
    """把秒数格式化为简短中文时长。"""
    seconds = max(0.0, seconds)
    if seconds < 60:
        return f"{seconds:.0f} 秒"
    minutes = seconds / 60
    if minutes < 60:
        return f"{minutes:.0f} 分钟"
    hours = minutes / 60
    if hours < 48:
        return f"{hours:.1f} 小时"
    return f"{hours / 24:.1f} 天"


def _format_time(timestamp: float) -> str:
    """格式化 Unix 时间戳。"""
    return datetime.fromtimestamp(timestamp).strftime("%Y-%m-%d %H:%M:%S")


def _truncate(text: str, limit: int) -> str:
    """裁剪过长文本。"""
    normalized = " ".join(str(text).split())
    if limit <= 0 or len(normalized) <= limit:
        return normalized
    return normalized[:limit].rstrip() + "..."
