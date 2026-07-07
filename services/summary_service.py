"""DFC Neo-Fatum Bridge 近期摘要服务。

复刻自 neo_fatum_chatter.services.summary_service。
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from src.app.plugin_system.api.log_api import get_logger
from src.kernel.concurrency import get_task_manager

from .compressor import compress_history, should_compress

if TYPE_CHECKING:
    from ..config import DFCNeoFatumBridgeConfig
    from ..domain.session_state import NFCSession
    from ..persistence.session_store import NFCSessionStore


logger = get_logger("dfc_neo_fatum_bridge.summary_service")


class SummaryService:
    """处理对话链摘要压缩触发。"""

    @staticmethod
    def maybe_schedule_compression(
        session: NFCSession,
        config: DFCNeoFatumBridgeConfig,
        chat_stream: Any,
        session_store: NFCSessionStore | None = None,
    ) -> bool:
        """按当前 session 状态决定是否调度近期摘要压缩。"""
        if not getattr(config.prompt, "summary_enabled", True):
            return False
        trigger_empty = not session.history_summary
        trigger_periodic = should_compress(session, config)
        if not (trigger_empty or trigger_periodic):
            return False

        reason = (
            "摘要为空（首次生成）"
            if trigger_empty
            else f"满足周期条件（{session.compress_round_count}轮）"
        )
        logger.info(
            f"[dfc_neo_fatum_bridge] 触发近期记忆压缩：流 {session.stream_id}，原因：{reason}"
        )
        get_task_manager().create_task(
            compress_history(session, config, chat_stream, session_store),
            name=f"dfc_neo_fatum_bridge_compress_{session.stream_id}",
        )
        return True
