"""DFC Neo-Fatum Bridge 超时处理器。

复刻自 neo_fatum_chatter.thinker.timeout_handler。
"""

from __future__ import annotations

import time
from typing import TYPE_CHECKING

from src.app.plugin_system.api.log_api import get_logger

from ..mental_log import MentalLogEntry
from ..models import NFCEventType

if TYPE_CHECKING:
    from ..config import DFCNeoFatumBridgeConfig
    from ..domain.session_state import NFCSession

logger = get_logger("dfc_neo_fatum_bridge.timeout")


class TimeoutHandler:
    """等待超时处理器。"""

    def __init__(self, config: DFCNeoFatumBridgeConfig) -> None:
        self._config = config

    def check_timeout(self, session: NFCSession) -> bool:
        """检查 Session 是否超时。"""
        return session.waiting_config.is_timeout()

    def handle_timeout(self, session: NFCSession) -> dict[str, object]:
        """处理超时，更新 Session 状态并返回超时上下文。"""
        elapsed = session.waiting_config.get_elapsed_seconds()
        expected = session.waiting_config.expected_reaction
        session.consecutive_timeout_count += 1

        timeout_entry = MentalLogEntry(
            event_type=NFCEventType.WAIT_TIMEOUT,
            timestamp=time.time(),
            elapsed_seconds=elapsed,
            content=f"等待超时，已等待 {elapsed:.0f} 秒",
        )
        session.mental_log.add(timeout_entry)

        last_bot_message = session.mental_log.get_last_bot_reply_content()

        session.clear_waiting()

        context: dict[str, object] = {
            "elapsed_seconds": elapsed,
            "expected_reaction": expected,
            "consecutive_timeouts": session.consecutive_timeout_count,
            "last_bot_message": last_bot_message,
        }

        logger.info(
            f"等待超时: stream={session.stream_id[:8]}, "
            f"elapsed={elapsed:.0f}s, "
            f"consecutive={session.consecutive_timeout_count}"
        )

        return context

    def should_give_up(self, session: NFCSession) -> bool:
        """判断是否应该放弃等待。"""
        max_timeouts = self._config.wait.max_consecutive_timeouts
        return session.consecutive_timeout_count >= max_timeouts
