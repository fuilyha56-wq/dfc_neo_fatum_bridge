"""DFC Neo-Fatum Bridge 提示词模块函数。

部分复刻自 neo_fatum_chatter.prompts.modules：
- 保留 build_proactive_context（构造主动发起富上下文）
- 保留 build_timeout_context（构造超时决策提示）
- register_dfc_neo_fatum_prompts 只注册 proactive + timeout 模板（不注册 system_prompt）
"""

from __future__ import annotations

import datetime

from src.core.prompt import get_prompt_manager, optional

from .templates import (
    DFC_NEO_FATUM_PROACTIVE_DECISION,
    DFC_NEO_FATUM_PROACTIVE_PROMPT,
    DFC_NEO_FATUM_TIMEOUT_PROMPT,
)


def register_dfc_neo_fatum_prompts() -> None:
    """注册 DFC Neo-Fatum Bridge 提示词模板到 PromptManager。

    在 plugin.on_plugin_loaded() 中调用一次即可。
    只注册 proactive + timeout 模板，不注册 system_prompt
    （bridge 不构建系统提示词，DFC 自己有 default_chatter_system_prompt）。
    """
    pm = get_prompt_manager()

    pm.get_or_create(
        name="dfc_neo_fatum_proactive_prompt",
        template=DFC_NEO_FATUM_PROACTIVE_PROMPT,
        policies={
            "current_time": optional(
                datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
            ),
            "silence_duration": optional("未知"),
            "recent_activity": optional("（无近期活动记录）"),
            "proactive_decision_instruction": optional(DFC_NEO_FATUM_PROACTIVE_DECISION),
        },
    )

    pm.get_or_create(
        name="dfc_neo_fatum_timeout_prompt",
        template=DFC_NEO_FATUM_TIMEOUT_PROMPT,
        policies={
            "timeout_situation": optional(""),
            "timeout_guidance": optional(""),
            "decision_instructions": optional(""),
        },
    )


async def build_proactive_context(
    silence_minutes: float,
    recent_activity: str,
    scheduled_reason: str = "",
) -> str:
    """构建主动发起上下文。"""
    pm = get_prompt_manager()
    tmpl = pm.get_template("dfc_neo_fatum_proactive_prompt")
    if not tmpl:
        return f"已沉默 {silence_minutes:.0f} 分钟"

    if silence_minutes >= 60:
        hours = silence_minutes / 60
        silence_str = f"{hours:.1f} 小时"
    else:
        silence_str = f"{silence_minutes:.0f} 分钟"

    decision_instruction = DFC_NEO_FATUM_PROACTIVE_DECISION

    result = await (
        tmpl.clone()
        .set("current_time", datetime.datetime.now().strftime("%Y-%m-%d %H:%M"))
        .set("silence_duration", silence_str)
        .set("recent_activity", recent_activity or "（无近期活动记录）")
        .set("proactive_decision_instruction", decision_instruction)
        .build()
    )

    if scheduled_reason:
        result = (
            f"【你在上次对话结束时为这次主动发起做了预约，预约理由：{scheduled_reason}】\n\n"
            + result
        )

    return result


def build_timeout_context(
    elapsed_seconds: float,
    expected_reaction: str,
    consecutive_timeouts: int,
    last_bot_message: str = "",
    max_consecutive_timeouts: int = 3,
) -> str:
    """构建等待超时决策上下文。

    Args:
        elapsed_seconds: 已等待秒数
        expected_reaction: 预期对方的反应
        consecutive_timeouts: 连续超时次数（含本次）
        last_bot_message: 最后一条 Bot 发送的消息
        max_consecutive_timeouts: 配置的连续超时上限
    """
    elapsed_minutes = elapsed_seconds / 60
    is_first = consecutive_timeouts == 1
    is_last = consecutive_timeouts >= max_consecutive_timeouts
    msg_snippet = last_bot_message or "（消息内容不可用）"

    if is_first:
        timeout_situation = (
            f"你发出消息已经过去 {elapsed_minutes:.0f} 分钟了，对方还没有回应。\n"
            f"**你发的最后一条消息**：「{msg_snippet}」"
        )
    else:
        timeout_situation = (
            f"你已经主动说了 {consecutive_timeouts} 次，对方一直没有回应。\n"
            f"距上次发消息已有 {elapsed_minutes:.0f} 分钟。\n"
            f"**你最后说的**：「{msg_snippet}」"
        )

    if is_last:
        timeout_guidance = (
            "你已经等了很久，对方始终没有出现。\n"
            "这种时候，你会怎么做？"
        )
    elif is_first:
        timeout_guidance = (
            "你想想：有没有什么没说完的话，或者忽然想到什么想跟对方说的？\n"
            "如果有，发出去就好；如果脑子里没什么，继续等一等也无妨。"
        )
    else:
        timeout_guidance = (
            "对方一直没有回复。\n"
            "你有没有真的需要说的内容——还是只是想打破沉默？"
        )

    if is_last:
        decision_instructions = (
            "本次等待到此为止，**不得**再设置新的等待。"
        )
    elif is_first:
        decision_instructions = (
            "可以调用 `send_text(...)` 发送消息，"
            "或调用 `set_reply_wait(seconds>0)` 继续等待，"
            "或调用 `set_reply_wait(seconds=0)` 结束等待。"
        )
    else:
        decision_instructions = (
            "如果确实有话说，可以调用 `send_text(...)` 发送消息；"
            "或调用 `set_reply_wait(seconds=0)` 结束等待。"
        )

    return DFC_NEO_FATUM_TIMEOUT_PROMPT.format(
        timeout_situation=timeout_situation,
        timeout_guidance=timeout_guidance,
        decision_instructions=decision_instructions,
    )
