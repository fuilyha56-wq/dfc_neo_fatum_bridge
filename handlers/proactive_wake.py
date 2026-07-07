"""DFC Neo-Fatum Bridge 主动唤醒模块。

改写自 neo_fatum_chatter.handlers.proactive_handler，差异：
- 不通过事件总线（NFC 用 NFC.proactive_trigger 事件 + ProactiveHandler 订阅）
- 直接由 scheduler 调用 wake_stream()
- 保留富上下文构建：recent_activity + scheduled_reason + build_proactive_context
"""

from __future__ import annotations

import time
import uuid
from typing import TYPE_CHECKING, Any

from src.app.plugin_system.api.log_api import get_logger
from src.app.plugin_system.api.stream_api import get_or_create_stream, get_stream

from ..prompts.modules import build_proactive_context

if TYPE_CHECKING:
    from ..config import DFCNeoFatumBridgeConfig
    from ..domain.session_state import NFCSession
    from ..persistence.session_store import NFCSessionStore

logger = get_logger("dfc_neo_fatum_bridge.proactive_wake")


async def wake_stream(
    session: NFCSession,
    scheduled_reason: str,
    config: DFCNeoFatumBridgeConfig,
    session_store: NFCSessionStore,
    allow_cold_start: bool = True,
) -> bool:
    """向目标私聊流注入系统触发消息并尝试启动流循环。

    Args:
        session: 目标会话状态
        scheduled_reason: 预约理由（来自 mark_triggered 读取）
        config: 插件配置
        session_store: 会话存储（用于冷启动时获取 platform/user_id）
        allow_cold_start: 目标流不在内存中时是否允许冷启动

    Returns:
        是否成功注入并唤醒
    """
    if not session.stream_id:
        return False

    stream_id = session.stream_id
    chat_stream = await get_stream(stream_id)
    is_cold_start = chat_stream is None

    if chat_stream is None:
        if not allow_cold_start:
            logger.debug(f"跳过冷启动唤醒 stream={stream_id[:8]}")
            return False
        if not session.platform or not session.user_id:
            logger.debug(f"缺少冷启动元信息 stream={stream_id[:8]}")
            return False
        try:
            chat_stream = await get_or_create_stream(
                stream_id=stream_id,
                platform=session.platform,
                user_id=session.user_id,
                chat_type="private",
            )
        except Exception as exc:
            logger.warning(f"冷启动流失败 stream={stream_id[:8]}: {exc}")
            return False

    context = chat_stream.context

    # 获取 user_id 和沉默时长
    target_user_id: str = session.user_id or ""
    silence_minutes: float = 0.0
    if session.last_activity_at:
        silence_minutes = (time.time() - session.last_activity_at) / 60

    # 构建近期活动摘要
    recent_activity = ""
    try:
        recent_msgs = context.history_messages[-5:] if context.history_messages else []
        if recent_msgs:
            lines = []
            for msg in recent_msgs:
                sender = getattr(msg, "sender_name", "") or "未知"
                content = (
                    getattr(msg, "processed_plain_text", "")
                    or str(getattr(msg, "content", ""))
                )
                lines.append(f"{sender}: {content}")
            recent_activity = "\n".join(lines)
    except Exception as exc:
        logger.debug(f"构建近期活动摘要失败: {exc}")

    # 构建富上下文
    proactive_content = "[主动发起] 你已经沉默很久了，主动找对方聊聊吧。"
    try:
        proactive_content = await build_proactive_context(
            silence_minutes=silence_minutes,
            recent_activity=recent_activity,
            scheduled_reason=scheduled_reason,
        )
    except Exception as exc:
        logger.debug(f"构建主动发起上下文失败，使用默认消息: {exc}")

    trigger_message = build_proactive_message(
        stream_id=stream_id,
        chat_stream=chat_stream,
        target_user_id=target_user_id,
        content=proactive_content,
    )
    context.add_unread_message(trigger_message)
    logger.debug(f"已注入 DFC Neo-Fatum Bridge 触发消息 stream={stream_id[:8]}")

    if is_cold_start:
        return await start_stream_loop(stream_id)
    else:
        from .stream_wakeup_adapter import wake_hot_stream

        wake_hot_stream(stream_id)
        return True


async def start_stream_loop(stream_id: str) -> bool:
    """启动目标流循环。"""
    try:
        from src.core.transport.distribution.stream_loop_manager import (
            get_stream_loop_manager,
        )

        loop_manager = get_stream_loop_manager()
        if not loop_manager.is_running:
            await loop_manager.start()
        return await loop_manager.start_stream_loop(stream_id)
    except Exception as exc:
        logger.warning(f"启动流循环失败 stream={stream_id[:8]}: {exc}")
        return False


def build_proactive_message(
    stream_id: str,
    chat_stream: Any,
    target_user_id: str = "",
    content: str = "[主动发起] 你已经沉默很久了，主动找对方聊聊吧。",
) -> Any:
    """构造一条用于主动发起的系统触发消息。"""
    from src.core.models.message import Message

    extra_kwargs: dict[str, Any] = {}
    if target_user_id:
        extra_kwargs["target_user_id"] = target_user_id

    return Message(
        message_id=f"dfc_neo_fatum_proactive_{uuid.uuid4().hex[:12]}",
        platform=chat_stream.platform or "unknown",
        stream_id=stream_id,
        sender_id=target_user_id or "system",
        sender_name="系统",
        content=content,
        processed_plain_text=content,
        time=time.time(),
        **extra_kwargs,
    )
