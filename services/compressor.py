"""DFC Neo-Fatum Bridge 近期记忆压缩模块。

复刻自 neo_fatum_chatter.services.compressor，关键差异：
- system_prompt 改用 default_chatter 的 PromptBuilder（DFC 的系统提示词）
- 不依赖 NFC 的 prompt_builder

异步生成"近期记忆摘要"（history_summary），覆盖最近 N 天的对话。
"""

from __future__ import annotations

import datetime
import time
from typing import TYPE_CHECKING, Any

from src.app.plugin_system.api.llm_api import create_llm_request, get_model_set_by_task
from src.app.plugin_system.api.log_api import get_logger
from src.app.plugin_system.api.stream_api import get_stream_messages
from src.kernel.llm import LLMContextManager, LLMPayload, ROLE, ReminderSourceSpec, Text

if TYPE_CHECKING:
    from ..config import DFCNeoFatumBridgeConfig
    from ..domain.session_state import NFCSession
    from ..persistence.session_store import NFCSessionStore


logger = get_logger("dfc_neo_fatum_bridge.compressor")


def create_compress_request(model_set: Any, stream_id: str) -> Any:
    """创建近期记忆压缩 LLM 请求。"""
    context_manager = LLMContextManager(
        reminder_sources=[
            ReminderSourceSpec(
                bucket="actor",
                wrap_with_system_tag=True,
            )
        ]
    )
    return create_llm_request(
        model_set,
        f"dfc_neo_fatum_bridge_compress_{stream_id}",
        context_manager=context_manager,
    )


async def _build_system_prompt(chat_stream: Any) -> str:
    """构建压缩用的 system_prompt。

    复用 default_chatter 的 PromptBuilder，让摘要风格与 DFC 主对话一致。
    fallback：若 DFC 不可用，用 core_config.personality 简单拼接。
    """
    try:
        from plugins.default_chatter.prompt_builder import (
            DefaultChatterPromptBuilder,
        )

        return await DefaultChatterPromptBuilder.build_system_prompt(
            None, chat_stream, extra=""
        )
    except Exception as exc:
        logger.debug(f"使用 DFC build_system_prompt 失败，回退到 personality: {exc}")

    try:
        from src.core.config import get_core_config

        personality = get_core_config().personality
        parts = []
        if personality.nickname:
            parts.append(f"你的名字是 {personality.nickname}。")
        if personality.personality_core:
            parts.append(f"核心设定：{personality.personality_core}")
        if personality.reply_style:
            parts.append(f"表达习惯：{personality.reply_style}")
        return "\n".join(parts) if parts else "你是一个对话助手。"
    except Exception as exc:
        logger.warning(f"构建 fallback system_prompt 失败: {exc}")
        return "你是一个对话助手。"


async def compress_history(
    session: NFCSession,
    config: DFCNeoFatumBridgeConfig,
    chat_stream: Any,
    session_store: NFCSessionStore | None = None,
) -> None:
    """对最近 N 天的对话生成近期记忆摘要，更新 session.history_summary。"""
    session.last_compress_at = time.time()
    if session_store is not None:
        async with session_store.lock(session.stream_id):
            await session_store.save(session)

    stream_id = session.stream_id
    days = config.prompt.compress_days_window
    since_ts = time.time() - days * 86400

    _FETCH_LIMIT = 10000
    _EFFECTIVE_LIMIT = 5000
    try:
        all_msgs = await get_stream_messages(stream_id=stream_id, limit=_FETCH_LIMIT)
    except Exception as exc:
        logger.warning(f"[dfc_neo_fatum_bridge] 压缩：读取 DB 消息失败：{exc}")
        return

    window_msgs = [m for m in all_msgs if _msg_time(m) >= since_ts]

    if len(window_msgs) > _EFFECTIVE_LIMIT:
        logger.warning(
            f"[dfc_neo_fatum_bridge] 压缩：流 {stream_id} 时间窗口内消息数 ({len(window_msgs)}) "
            f"超过上限 ({_EFFECTIVE_LIMIT})，仅保留最近 {_EFFECTIVE_LIMIT} 条"
        )
        window_msgs = window_msgs[-_EFFECTIVE_LIMIT:]

    if not window_msgs:
        logger.debug(f"[dfc_neo_fatum_bridge] 压缩：流 {stream_id} 最近 {days} 天无消息，跳过")
        return

    bot_id = str(getattr(chat_stream, "bot_id", "") or "")
    formatted_lines: list[str] = []

    for msg in window_msgs:
        ts = _msg_time(msg)
        try:
            time_str = datetime.datetime.fromtimestamp(ts).strftime(
                "%Y-%m-%d %H:%M:%S"
            )
        except (OSError, ValueError, OverflowError):
            continue

        text = (getattr(msg, "processed_plain_text", "") or "").strip()
        if not text:
            continue

        sender_id = str(getattr(msg, "sender_id", ""))
        message_id = str(getattr(msg, "message_id", "") or "")
        sender = getattr(msg, "sender_name", "用户")

        is_bot = bool(
            (bot_id and sender_id == bot_id)
            or message_id.startswith("action_send_text")
            or message_id.startswith("action_nfc_reply")
        )
        if is_bot:
            formatted_lines.append(f"[{time_str}] 你回复：{text}")
        else:
            formatted_lines.append(f"[{time_str}] {sender}说：{text}")

    if not formatted_lines:
        logger.debug(f"[dfc_neo_fatum_bridge] 压缩：流 {stream_id} 格式化后无有效内容，跳过")
        return

    _merge_mental_log(formatted_lines, session, since_ts)
    formatted_lines.sort()

    history_text = "\n".join(formatted_lines)

    now_str = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
    user_name = (
        getattr(chat_stream, "partner_name", None)
        or getattr(chat_stream, "group_name", None)
        or "对方"
    )

    try:
        system_prompt = await _build_system_prompt(chat_stream)
    except Exception as exc:
        logger.warning(f"[dfc_neo_fatum_bridge] 压缩：构建 system_prompt 失败：{exc}")
        return

    min_chars = config.prompt.compress_min_chars
    max_chars = config.prompt.compress_max_chars

    compress_instruction = (
        f"当前时间：{now_str}\n\n"
        f"以下是你与{user_name}之间最近 {days:.0f} 天的对话记录。\n\n"
        f"【近期对话记录】\n{history_text}\n\n"
        "请你以第一人称（'我'）写一段简洁的近期记忆摘要，要求：\n"
        "1. 覆盖上述对话中你认为值得记住的内容\n"
        "2. 保留时间感：无需精确到秒，但重要节点要有相对时间描述（如'昨天深夜'、'今天下午'、'前天'）\n"
        "3. 保留关键情感节点、对方的重要信息、承诺与期待\n"
        f"4. 字数控制在 {min_chars}-{max_chars} 字，用感性而真实的自然语言\n"
        "5. 不要包含任何 JSON 或结构化标记，直接输出摘要正文"
    )

    try:
        model_set = get_model_set_by_task(config.prompt.compress_model_task)
    except Exception as exc:
        logger.warning(f"[dfc_neo_fatum_bridge] 压缩：获取模型失败：{exc}")
        return

    llm_request = create_compress_request(model_set, stream_id)
    llm_request.add_payload(LLMPayload(ROLE.SYSTEM, Text(system_prompt)))
    llm_request.add_payload(LLMPayload(ROLE.USER, Text(compress_instruction)))

    try:
        llm_response = await llm_request.send()
        summary = (await llm_response or "").strip()
    except Exception as exc:
        logger.warning(f"[dfc_neo_fatum_bridge] 压缩：LLM 调用失败：{exc}")
        return

    if not summary:
        logger.warning("[dfc_neo_fatum_bridge] 压缩：LLM 返回空摘要，跳过")
        return

    now_ts = time.time()
    session.history_summary = summary
    session.last_compress_at = now_ts
    session.compress_round_count = 0
    if session_store is not None:
        async with session_store.lock(stream_id):
            latest_session = await session_store.get(stream_id)
            if latest_session is None:
                await session_store.save(session)
            else:
                latest_session.history_summary = summary
                latest_session.last_compress_at = now_ts
                latest_session.compress_round_count = 0
                await session_store.save(latest_session)
    logger.info(
        f"[dfc_neo_fatum_bridge] 近期记忆压缩完成：流 {stream_id}，"
        f"覆盖 {len(formatted_lines)} 条消息，"
        f"摘要 {len(summary)} 字"
    )


def should_compress(session: NFCSession, config: DFCNeoFatumBridgeConfig) -> bool:
    """判断是否应触发压缩。"""
    every_n = config.prompt.compress_every_n_rounds
    if every_n <= 0:
        return False

    if session.compress_round_count < every_n:
        return False

    min_interval = config.prompt.min_compress_interval_minutes * 60
    if time.time() - session.last_compress_at < min_interval:
        return False

    return True


def _msg_time(msg: Any) -> float:
    """获取消息时间戳。"""
    t = getattr(msg, "time", None)
    return float(t) if isinstance(t, (int, float)) else 0.0


def _merge_mental_log(
    lines: list[str],
    session: NFCSession,
    since_ts: float,
) -> None:
    """将 mental_log 中的 BOT_PLANNING thought 合并入 lines。"""
    from ..models import NFCEventType

    mental_log = getattr(session, "mental_log", None)
    if not mental_log:
        return

    for entry in mental_log.entries:
        if entry.timestamp < since_ts:
            continue
        if entry.event_type != NFCEventType.BOT_PLANNING or not entry.thought:
            continue
        try:
            time_str = datetime.datetime.fromtimestamp(entry.timestamp).strftime(
                "%Y-%m-%d %H:%M:%S"
            )
        except (OSError, ValueError, OverflowError):
            continue
        lines.append(f"[{time_str}] （你的内心：{entry.thought}）")
