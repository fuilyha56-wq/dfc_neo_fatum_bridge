"""DFC Neo-Fatum Bridge 调度封装。

基于框架 UnifiedScheduler，周期检查：
1. 模型预约到期触发（allow_cold_start=true）
2. 等待超时触发（allow_cold_start=false，热流才需要）
3. 沉默主动触发（三级判定）

触发后通过 handlers.proactive_wake.wake_stream 注入系统消息唤醒 DFC。
"""

from __future__ import annotations

import time

from src.app.plugin_system.api.log_api import get_logger
from src.kernel.scheduler import TriggerType, get_unified_scheduler

from .config import DFCNeoFatumBridgeConfig
from .handlers.proactive_wake import wake_stream
from .mental_log import MentalLogEntry
from .models import NFCEventType
from .persistence.session_store import NFCSessionStore
from .thinker.proactive import ProactiveThinker

logger = get_logger("dfc_neo_fatum_bridge.scheduler")

_TASK_NAME = "dfc_neo_fatum_bridge_check"


class DFCNeoFatumScheduler:
    """DFC Neo-Fatum Bridge 周期检查器。"""

    def __init__(
        self,
        config: DFCNeoFatumBridgeConfig,
        session_store: NFCSessionStore,
    ) -> None:
        self._config = config
        self._session_store = session_store
        self._thinker = ProactiveThinker(config=config, session_store=session_store)

    async def start(self) -> None:
        """启动周期检查任务。"""
        if not self._config.plugin.enabled:
            return
        scheduler = get_unified_scheduler()
        if not scheduler.get_statistics().get("is_running", False):
            await scheduler.start()
        await scheduler.create_schedule(
            callback=self.check_all_sessions,
            trigger_type=TriggerType.TIME,
            trigger_config={
                "interval_seconds": max(1, self._config.proactive.check_interval)
            },
            is_recurring=True,
            task_name=_TASK_NAME,
            force_overwrite=True,
        )
        logger.info("DFC Neo-Fatum Bridge 调度检查已启动")

    async def stop(self) -> None:
        """停止周期检查任务。"""
        scheduler = get_unified_scheduler()
        await scheduler.remove_schedule_by_name(_TASK_NAME)

    async def check_all_sessions(self) -> None:
        """检查全部已知会话并触发需要唤醒的流。"""
        if not self._config.plugin.enabled:
            return

        # 1. ProactiveThinker 检查预约到期 + 沉默触发
        triggered_stream_ids = await self._thinker.check_all_sessions()

        for stream_id in triggered_stream_ids:
            await self._trigger_one(stream_id, trigger_type="proactive")

        # 2. 检查等待超时（NFC 的 TimeoutHandler 不在 check_all_sessions 里）
        await self._check_wait_timeouts()

    async def _trigger_one(self, stream_id: str, trigger_type: str) -> None:
        """处理一次主动触发：标记 + 注入触发消息。"""
        scheduled_reason = await self._thinker.mark_triggered(stream_id)

        async with self._session_store.lock(stream_id):
            session = await self._session_store.get(stream_id)
            if session is None:
                return
            reason = scheduled_reason or "主动思考触发。"
            session.mental_log.add(
                MentalLogEntry(
                    event_type=NFCEventType.PROACTIVE_TRIGGER,
                    content=reason,
                    metadata={"trigger_type": trigger_type},
                )
            )
            await self._session_store.save(session)
        allow_cold_start = self._config.proactive.wake_cold_stream
        success = await wake_stream(
            session=session,
            scheduled_reason=scheduled_reason,
            config=self._config,
            session_store=self._session_store,
            allow_cold_start=allow_cold_start,
        )
        if success:
            logger.info(
                f"DFC Neo-Fatum Bridge 已唤醒 stream={stream_id[:8]} trigger={trigger_type}"
            )

    async def _check_wait_timeouts(self) -> None:
        """检查所有缓存 session 的等待超时。"""
        cached = self._session_store.get_all_cached()
        now = time.time()
        for stream_id, session in cached.items():
            if not session.is_waiting():
                continue
            if not session.waiting_config.is_timeout():
                continue

            # 超时触发
            async with self._session_store.lock(stream_id):
                session = await self._session_store.get(stream_id)
                if session is None or not session.is_waiting():
                    return
                if not session.waiting_config.is_timeout():
                    return

                elapsed = session.waiting_config.get_elapsed_seconds()
                expected = session.waiting_config.expected_reaction
                session.consecutive_timeout_count += 1
                session.mental_log.add(
                    MentalLogEntry(
                        event_type=NFCEventType.WAIT_TIMEOUT,
                        timestamp=now,
                        elapsed_seconds=elapsed,
                        content=f"等待超时，已等待 {elapsed:.0f} 秒",
                    )
                )
                last_bot_msg = session.mental_log.get_last_bot_reply_content()
                session.clear_waiting()
                await self._session_store.save(session)

            # 构造超时触发消息
            from .prompts.modules import build_timeout_context

            timeout_content = build_timeout_context(
                elapsed_seconds=elapsed,
                expected_reaction=expected,
                consecutive_timeouts=session.consecutive_timeout_count,
                last_bot_message=last_bot_msg,
                max_consecutive_timeouts=self._config.wait.max_consecutive_timeouts,
            )
            await self._inject_timeout_trigger(stream_id, session, timeout_content)

    async def _inject_timeout_trigger(
        self,
        stream_id: str,
        session: object,
        content: str,
    ) -> None:
        """注入超时触发消息到目标流。"""
        try:
            from src.app.plugin_system.api.stream_api import get_stream

            chat_stream = await get_stream(stream_id)
            if chat_stream is None:
                logger.debug(f"超时触发跳过：流不在内存 stream={stream_id[:8]}")
                return

            from .handlers.proactive_wake import build_proactive_message

            trigger_message = build_proactive_message(
                stream_id=stream_id,
                chat_stream=chat_stream,
                target_user_id=getattr(session, "user_id", "") or "",
                content=content,
            )
            chat_stream.context.add_unread_message(trigger_message)

            from .handlers.stream_wakeup_adapter import wake_hot_stream

            wake_hot_stream(stream_id)
            logger.info(
                f"DFC Neo-Fatum Bridge 超时触发 stream={stream_id[:8]} "
                f"consecutive={getattr(session, 'consecutive_timeout_count', 0)}"
            )
        except Exception as exc:
            logger.warning(f"注入超时触发失败 stream={stream_id[:8]}: {exc}")
