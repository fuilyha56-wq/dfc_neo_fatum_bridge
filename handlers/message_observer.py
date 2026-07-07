"""DFC Neo-Fatum Bridge 消息观察处理器。

监听消息接收与发送事件，更新 NFCSession：
- 用户消息到达：add_user_message（更新 activity_hours、mental_log、清除等待状态）
- Bot 消息发送：add_bot_planning（thought 留空，由 set_reply_wait 单独记录）
"""

from __future__ import annotations

import time
from typing import Any

from src.app.plugin_system.api.event_api import EventDecision
from src.app.plugin_system.api.log_api import get_logger
from src.app.plugin_system.base import BaseEventHandler
from src.app.plugin_system.types import EventType, Message

from ..config import DFCNeoFatumBridgeConfig
from ..services.state_service import DFCNeoFatumStateService

logger = get_logger("dfc_neo_fatum_bridge.message")


class DFCNeoFatumMessageObserver(BaseEventHandler):
    """观察私聊消息收发并更新 NFCSession。"""

    handler_name: str = "dfc_neo_fatum_message_observer"
    handler_description: str = "记录私聊消息收发状态并维护心理活动流"
    weight: int = 5
    intercept_message: bool = False
    init_subscribe: list[EventType] = [EventType.ON_MESSAGE_RECEIVED, EventType.ON_MESSAGE_SENT]

    def get_config(self) -> DFCNeoFatumBridgeConfig:
        """获取插件配置。"""
        return self.plugin.get_config()  # type: ignore[attr-defined]

    async def execute(
        self,
        event_name: str,
        params: dict[str, Any],
    ) -> tuple[EventDecision, dict[str, Any]]:
        """处理消息收发事件。"""
        config = self.get_config()
        if not config.plugin.enabled:
            return EventDecision.SUCCESS, params

        message = params.get("message")
        if not isinstance(message, Message):
            return EventDecision.PASS, params

        chat_type = getattr(message.chat_type, "value", message.chat_type)
        if config.plugin.private_only and str(chat_type) != "private":
            return EventDecision.SUCCESS, params

        normalized_event_name = str(getattr(event_name, "value", event_name))
        if normalized_event_name == EventType.ON_MESSAGE_RECEIVED.value:
            await self._on_message_received(message)
        elif normalized_event_name == EventType.ON_MESSAGE_SENT.value:
            await self._on_message_sent(message)

        return EventDecision.SUCCESS, params

    async def _on_message_received(self, message: Message) -> None:
        """记录用户消息到达。"""
        stream_id = message.stream_id
        if not stream_id:
            return

        content = _message_text(message)
        msg_time = (
            float(message.time)
            if isinstance(message.time, (int, float))
            else time.time()
        )

        service = DFCNeoFatumStateService(plugin=self.plugin)
        await service.on_user_message(
            stream_id=stream_id,
            content=content,
            user_name=message.sender_name or "",
            user_id=message.sender_id or "",
            platform=message.platform or "",
            timestamp=msg_time,
            message_id=message.message_id,
        )

    async def _on_message_sent(self, message: Message) -> None:
        """记录 Bot 消息发送。"""
        stream_id = message.stream_id
        if not stream_id:
            return

        content = _message_text(message)
        target_user_id = str(message.extra.get("target_user_id") or "") if hasattr(message, "extra") else ""

        service = DFCNeoFatumStateService(plugin=self.plugin)
        await service.on_bot_message(
            stream_id=stream_id,
            content=content,
            platform=message.platform or "",
            target_user_id=target_user_id,
        )


def _message_text(message: Message) -> str:
    """提取消息文本并做轻量裁剪。"""
    content = message.processed_plain_text
    if not content:
        content = message.content if isinstance(message.content, str) else str(message.content)
    text = " ".join(str(content).split())
    if len(text) > 180:
        return text[:180].rstrip() + "..."
    return text
