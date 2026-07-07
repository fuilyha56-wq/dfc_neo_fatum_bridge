"""DFC Neo-Fatum Bridge 决策对象。

简化版：只保留 ProactiveSchedule，用于 schedule_proactive action
与 ProactiveService 之间的数据传递。完整的 Decision 是 chatter 内部
概念，bridge 不需要。
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(slots=True)
class ProactiveSchedule:
    """主动思考预约决策。

    由 schedule_proactive action 构造，由 ProactiveService.apply_schedule
    应用到 session。
    """

    delay_minutes: int = 0
    """预约延迟分钟数，0 表示取消预约"""

    reason: str = ""
    """预约理由，触发时会注入到主动发起上下文"""
