"""DFC Neo-Fatum Bridge 共享数据类型。

复刻自 neo_fatum_chatter.models，保持与 NFC 状态结构兼容，
但本插件不依赖 neo_fatum_chatter 包，所有类型在此独立定义。
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Any


# 控制流常量（保留以兼容 mental_log 的 action 描述，但 bridge 不暴露 chatter action）
SEND_TEXT: str = "send_text"


@dataclass
class ToolCallResult:
    """工具调用解析结果。

    Bridge 不解析 LLM 决策，但 set_reply_wait / schedule_proactive 等
    action 的执行结果会以该结构统一传递给 state_service。
    """

    thought: str = ""
    """LLM 内心想法（来自 set_reply_wait 的 thought 参数）"""

    expected_reaction: str = ""
    """LLM 预期对方的反应"""

    max_wait_seconds: float = 0.0
    """LLM 愿意等待的最长时间（秒），0 表示不等待"""

    mood: str = ""
    """LLM 当前心情"""

    actions: list[dict[str, Any]] = field(default_factory=list)
    """动作列表，每项包含 type + 对应参数"""

    has_reply: bool = False
    """是否包含回复调用（bridge 中恒为 False，DFC 的 send_text 不经此路径）"""

    has_do_nothing: bool = False

    has_third_party: bool = False

    has_info_tool: bool = False

    @property
    def has_meaningful_action(self) -> bool:
        """是否包含任何有效动作。"""
        return self.has_reply or self.has_do_nothing or self.has_third_party


class NFCEventType(Enum):
    """活动流事件类型，用于标记 mental_log 中不同类型的事件。"""

    USER_MESSAGE = "user_message"
    BOT_PLANNING = "bot_planning"
    WAITING_START = "waiting_start"
    WAITING_UPDATE = "waiting_update"
    REPLY_IN_TIME = "reply_in_time"
    REPLY_LATE = "reply_late"
    WAIT_TIMEOUT = "wait_timeout"
    PROACTIVE_TRIGGER = "proactive_trigger"
    USER_INTERRUPTED = "user_interrupted"

    def __str__(self) -> str:
        return self.value


@dataclass
class WaitingConfig:
    """等待配置，当 Bot 发送消息后设置的等待参数。"""

    expected_reaction: str = ""
    max_wait_seconds: float = 0.0
    started_at: float = 0.0
    followup_count: int = 0

    def is_active(self) -> bool:
        """是否正在等待。"""
        return self.max_wait_seconds > 0 and self.started_at > 0

    def get_elapsed_seconds(self) -> float:
        """获取已等待时间（秒）。"""
        if not self.is_active():
            return 0.0
        return time.time() - self.started_at

    def is_timeout(self) -> bool:
        """是否已超时。"""
        if not self.is_active():
            return False
        return self.get_elapsed_seconds() >= self.max_wait_seconds

    def get_progress(self) -> float:
        """获取等待进度 (0.0~1.0)。"""
        if not self.is_active() or self.max_wait_seconds <= 0:
            return 0.0
        return min(self.get_elapsed_seconds() / self.max_wait_seconds, 1.0)

    def reset(self) -> None:
        """重置等待配置。"""
        self.expected_reaction = ""
        self.max_wait_seconds = 0.0
        self.started_at = 0.0
        self.followup_count = 0

    def to_dict(self) -> dict[str, Any]:
        """序列化为字典。"""
        return {
            "expected_reaction": self.expected_reaction,
            "max_wait_seconds": self.max_wait_seconds,
            "started_at": self.started_at,
            "followup_count": self.followup_count,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> WaitingConfig:
        """从字典反序列化。"""
        return cls(
            expected_reaction=data.get("expected_reaction", ""),
            max_wait_seconds=float(data.get("max_wait_seconds", 0)),
            started_at=float(data.get("started_at", 0)),
            followup_count=int(data.get("followup_count", 0)),
        )
