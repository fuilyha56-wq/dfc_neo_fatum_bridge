"""DFC Neo-Fatum Bridge 状态服务。

统一封装 NFCSession 的读写、心理活动追加、回复等待（含 mood）、
预约思考、用户习惯与 prompt 状态渲染，供 Action、EventHandler、
Scheduler 复用。

参考自 dfc_kokoro_bridge.services.state_service，但对接 NFCSession
的完整字段集，并增加 mood_history 写入。
"""

from __future__ import annotations

import time
from typing import Any

from src.app.plugin_system.base import BaseService

from ..config import DFCNeoFatumBridgeConfig
from ..domain.decision import ProactiveSchedule
from ..domain.session_state import NFCSession
from ..mental_log import MentalLogEntry
from ..models import NFCEventType, WaitingConfig
from ..services.proactive_service import ProactiveService
from ..state_renderer import render_session_state

logger = get_logger("dfc_neo_fatum_bridge.state_service") if False else None
try:
    from src.app.plugin_system.api.log_api import get_logger as _get_logger

    logger = _get_logger("dfc_neo_fatum_bridge.state_service")
except Exception:  # pragma: no cover
    logger = None  # type: ignore[assignment]


class DFCNeoFatumStateService(BaseService):
    """DFC Neo-Fatum Bridge 状态服务。"""

    service_name: str = "dfc_neo_fatum_state"
    service_description: str = "维护 DFC 私聊心理状态、等待状态、预约思考与用户画像"
    version: str = "1.0.0"

    def get_config(self) -> DFCNeoFatumBridgeConfig:
        """获取插件配置。"""
        return self.plugin.get_config()  # type: ignore[attr-defined]

    def get_store(self):
        """获取插件级会话存储。"""
        return self.plugin.session_store  # type: ignore[attr-defined]

    # ── 会话读写 ────────────────────────────────────────────

    async def get_or_create_session(
        self,
        stream_id: str,
        platform: str = "",
        user_id: str = "",
    ) -> NFCSession:
        """获取或创建会话状态并补充元信息。"""
        store = self.get_store()
        config = self.get_config()
        async with store.lock(stream_id):
            session = await store.get_or_create(stream_id)
            changed = False
            if platform and session.platform != platform:
                session.platform = platform
                changed = True
            if user_id and session.user_id != user_id:
                session.user_id = user_id
                changed = True
            if len(session.mental_log) > config.prompt.max_log_entries:
                # 重建 mental_log 以应用新上限
                from ..mental_log import MentalLog

                new_log = MentalLog(max_entries=config.prompt.max_log_entries)
                for entry in session.mental_log.entries:
                    new_log.add(entry)
                session.mental_log = new_log
                changed = True
            if changed:
                await store.save(session)
            return session

    async def save_session(self, session: NFCSession) -> None:
        """保存会话状态。"""
        await self.get_store().save(session)

    # ── 心理活动追加 ────────────────────────────────────────────

    async def add_entry(
        self,
        stream_id: str,
        event_type: NFCEventType,
        content: str,
        metadata: dict[str, Any] | None = None,
    ) -> NFCSession:
        """追加心理活动记录。"""
        store = self.get_store()
        config = self.get_config()
        async with store.lock(stream_id):
            session = await store.get_or_create(stream_id)
            entry = MentalLogEntry(
                event_type=event_type,
                content=content,
                metadata=metadata or {},
            )
            session.mental_log.add(entry)
            session.last_activity_at = time.time()
            await store.save(session)
            return session

    # ── 回复等待 ────────────────────────────────────────────

    async def set_reply_wait(
        self,
        stream_id: str,
        raw_seconds: float,
        reason: str = "",
        expected_reaction: str = "",
        thought: str = "",
        mood: str = "",
    ) -> tuple[bool, str]:
        """设置回复等待状态。

        与 kokoro_bridge 的差异：
        - 写入 WaitingConfig（NFC 风格，含 started_at）
        - 写入 mood_history（NFC 特色）
        - 写入 mental_log 的 WAITING_START / WAITING_UPDATE 事件
        - 达到上限时拒绝（同 kokoro_bridge）
        """
        store = self.get_store()
        config = self.get_config()
        async with store.lock(stream_id):
            session = await store.get_or_create(stream_id)

            if raw_seconds > 0 and config.wait.is_limit_reached(
                session.consecutive_timeout_count
            ):
                session.mental_log.add(
                    MentalLogEntry(
                        event_type=NFCEventType.WAITING_UPDATE,
                        content="已达到连续回复等待上限，拒绝继续设置等待。",
                        metadata={
                            "raw_seconds": raw_seconds,
                            "consecutive_timeout_count": session.consecutive_timeout_count,
                            "max_consecutive_timeouts": config.wait.max_consecutive_timeouts,
                        },
                    )
                )
                await store.save(session)
                return False, "已达到连续回复等待上限，不能继续设置回复等待"

            seconds = config.wait.apply_rules(
                raw_seconds, session.consecutive_timeout_count
            )

            # 记录 mood（无论是否实际等待都记录）
            if mood.strip():
                session.record_mood(mood)

            if seconds <= 0:
                session.clear_waiting()
                session.mental_log.add(
                    MentalLogEntry(
                        event_type=NFCEventType.WAITING_UPDATE,
                        content="已取消回复等待。",
                        metadata={"raw_seconds": raw_seconds, "reason": reason},
                        mood=mood,
                    )
                )
                await store.save(session)
                return True, "已取消回复等待"

            waiting_config = WaitingConfig(
                expected_reaction=expected_reaction,
                max_wait_seconds=seconds,
                started_at=time.time(),
            )
            session.set_waiting(waiting_config)

            content_parts = [f"设置回复等待 {seconds:.0f} 秒。"]
            if reason:
                content_parts.append(reason)
            if thought.strip():
                content_parts.append(f"内心思考：{thought.strip()}")
            if mood.strip():
                content_parts.append(f"此刻心情：{mood.strip()}")

            session.mental_log.add(
                MentalLogEntry(
                    event_type=NFCEventType.WAITING_START,
                    content=" ".join(content_parts).strip(),
                    thought=thought.strip(),
                    expected_reaction=expected_reaction,
                    max_wait_seconds=seconds,
                    mood=mood,
                    metadata={
                        "seconds": seconds,
                        "raw_seconds": raw_seconds,
                        "reason": reason,
                    },
                )
            )
            await store.save(session)
            return True, f"已设置回复等待 {seconds:.0f} 秒"

    # ── 主动思考预约 ────────────────────────────────────────────

    async def apply_proactive_schedule(
        self,
        stream_id: str,
        schedule: ProactiveSchedule,
    ) -> tuple[bool, str]:
        """应用主动思考预约。

        Bridge 版直接写入 session（不像 NFC 由 chatter 提交阶段统一应用），
        因为 bridge 没有 chatter 主循环，action 调用即终态。
        """
        store = self.get_store()
        config = self.get_config()
        async with store.lock(stream_id):
            session = await store.get_or_create(stream_id)

            if schedule.delay_minutes == 0:
                ProactiveService.apply_schedule(session, schedule)
                session.mental_log.add(
                    MentalLogEntry(
                        event_type=NFCEventType.WAITING_UPDATE,
                        content="已取消主动思考预约。",
                    )
                )
                await store.save(session)
                return True, "已取消当前主动思考预约"

            # 夹到配置范围
            clamped = ProactiveSchedule(
                delay_minutes=max(
                    config.proactive.schedule_min_minutes,
                    min(
                        schedule.delay_minutes,
                        config.proactive.schedule_max_minutes,
                    ),
                ),
                reason=schedule.reason,
            )
            ProactiveService.apply_schedule(session, clamped)
            session.mental_log.add(
                MentalLogEntry(
                    event_type=NFCEventType.WAITING_UPDATE,
                    content=(
                        f"预约 {clamped.delay_minutes} 分钟后主动思考。"
                        f"{clamped.reason}".strip()
                    ),
                    metadata={
                        "delay_minutes": clamped.delay_minutes,
                        "raw_delay_minutes": schedule.delay_minutes,
                    },
                )
            )
            await store.save(session)
            return True, f"已预约在 {clamped.delay_minutes} 分钟后主动思考"

    # ── 用户习惯 ────────────────────────────────────────────

    async def record_habit(
        self,
        stream_id: str,
        habit_text: str,
        category: str = "",
    ) -> tuple[bool, str]:
        """记录用户习惯观察。"""
        store = self.get_store()
        async with store.lock(stream_id):
            session = await store.get_or_create(stream_id)
            session.add_habit(habit_text, category)
            await store.save(session)
            count = len(session.user_habits)
        cat_info = f" [{category.strip()}]" if category.strip() else ""
        return True, f"已记录习惯{cat_info}，当前共 {count} 条观察"

    async def get_habits(
        self,
        stream_id: str,
        category: str = "",
    ) -> list[dict[str, Any]]:
        """查询用户习惯观察。"""
        store = self.get_store()
        session = await store.peek(stream_id)
        if session is None:
            return []
        return session.get_habits(category)

    # ── 状态渲染 ────────────────────────────────────────────

    async def render_prompt_state(self, stream_id: str) -> str:
        """渲染指定流的 prompt 注入状态。"""
        session = await self.get_store().get(stream_id)
        if session is None:
            return ""
        return render_session_state(session, self.get_config())

    # ── 消息事件回调（供 message_observer 调用） ────────────────────

    async def on_user_message(
        self,
        stream_id: str,
        content: str,
        user_name: str,
        user_id: str,
        platform: str,
        timestamp: float | None = None,
        message_id: str = "",
    ) -> None:
        """处理用户消息到达事件。"""
        store = self.get_store()
        async with store.lock(stream_id):
            session = await store.get_or_create(stream_id)
            if platform and session.platform != platform:
                session.platform = platform
            if user_id and session.user_id != user_id:
                session.user_id = user_id
            session.add_user_message(
                content=content,
                user_name=user_name,
                user_id=user_id,
                timestamp=timestamp,
                message_id=message_id,
            )
            # 收到新消息清除等待与触发状态
            session.waiting_config.reset()
            await store.save(session)

    async def on_bot_message(
        self,
        stream_id: str,
        content: str,
        platform: str = "",
        target_user_id: str = "",
        timestamp: float | None = None,
    ) -> None:
        """处理 Bot 消息发送事件。

        Bridge 中 thought 留空（DFC 的 send_text 不带 thought 参数，
        thought 由 set_reply_wait 单独记录）。
        """
        store = self.get_store()
        async with store.lock(stream_id):
            session = await store.get_or_create(stream_id)
            if platform and session.platform != platform:
                session.platform = platform
            if target_user_id and session.user_id != target_user_id:
                session.user_id = target_user_id
            session.add_bot_planning(
                thought="",
                actions=[{"type": "send_text", "content": content}],
            )
            await store.save(session)
