"""DFC Neo-Fatum Bridge 超时服务。

简化版：只保留 check_timeout + handle_timeout，砍掉 LLM payload 构建
（那是 chatter 内部用的）。bridge 的超时触发由 scheduler 直接走 wake。
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from src.app.plugin_system.api.log_api import get_logger

from ..thinker.timeout_handler import TimeoutHandler

if TYPE_CHECKING:
    from ..config import DFCNeoFatumBridgeConfig
    from ..domain.session_state import NFCSession


logger = get_logger("dfc_neo_fatum_bridge.timeout_service")


class TimeoutService:
    """封装等待超时处理。"""

    def __init__(self, config: DFCNeoFatumBridgeConfig) -> None:
        self._config = config
        self._handler = TimeoutHandler(config)

    def check_timeout(self, session: NFCSession) -> bool:
        """检查是否达到超时条件。"""
        return self._handler.check_timeout(session)

    def handle_timeout(self, session: NFCSession) -> dict[str, object]:
        """处理超时，返回超时上下文。"""
        return self._handler.handle_timeout(session)

    def should_give_up(self, session: NFCSession) -> bool:
        """判断是否应放弃等待。"""
        return self._handler.should_give_up(session)
