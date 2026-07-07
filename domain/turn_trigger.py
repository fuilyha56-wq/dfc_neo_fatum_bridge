"""DFC Neo-Fatum Bridge 回合触发分类。

复刻自 neo_fatum_chatter.domain.turn_trigger。
Bridge 不直接使用，但保留以兼容状态分类语义。
"""

from __future__ import annotations

from enum import Enum


class TurnTrigger(Enum):
    """回合触发类型。"""

    NEW_MESSAGES = "new_messages"
    FOLLOWUP_TOOL_RESULT = "followup_tool_result"
    TIMEOUT_EXPIRED = "timeout_expired"
    IDLE_WAIT = "idle_wait"
    PROACTIVE = "proactive"

    def __str__(self) -> str:
        return self.value


def classify_turn_trigger(
    has_new_messages: bool,
    is_timeout: bool,
    is_proactive: bool = False,
) -> TurnTrigger:
    """根据输入信号分类当前回合的触发原因。

    Args:
        has_new_messages: 是否有新消息到达
        is_timeout: 是否由等待超时触发
        is_proactive: 是否由主动发起触发

    Returns:
        TurnTrigger 枚举值
    """
    if is_proactive:
        return TurnTrigger.PROACTIVE
    if is_timeout:
        return TurnTrigger.TIMEOUT_EXPIRED
    if has_new_messages:
        return TurnTrigger.NEW_MESSAGES
    return TurnTrigger.IDLE_WAIT
