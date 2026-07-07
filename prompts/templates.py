"""DFC Neo-Fatum Bridge 提示词模板。

部分复刻自 neo_fatum_chatter.prompts.templates：
- 保留 NFC_PROACTIVE_DECISION_TOOL_CALLING（主动发起决策指令）
- 保留 NFC_PROACTIVE_PROMPT（主动发起提示词）
- 保留 NFC_TIMEOUT_PROMPT（超时决策提示词）
- 砍掉 NFC_SYSTEM_PROMPT（bridge 不构建系统提示词，DFC 自己有）
- 砍掉 NFC_REPLY_MODE_TOOL_CALLING（DFC 自己有 send_text 工具说明）

模板名改为 dfc_neo_fatum_* 前缀，避免与 NFC 包冲突。
"""

from __future__ import annotations

# ─── 主动发起决策指令 ──────────────────────────
DFC_NEO_FATUM_PROACTIVE_DECISION = """如果你产生了真实的表达欲，请通过 DFC 的 `send_text` 工具来执行你的决策。
如果你认为目前的沉默是有意义的，请通过 `pass_and_wait` 工具来保持对话状态。"""


# ─── 主动发起提示词 ────────────────────────────────────────────
DFC_NEO_FATUM_PROACTIVE_PROMPT = """<spontaneous_thought>
现在是 {current_time}。
你正在思考接下来的互动。
距离你们上次对话已经过去了 {silence_duration}。
你们近期的互动轨迹如下：
{recent_activity}
</spontaneous_thought>

<reflection_guidance>
此时此刻，你突然想起了对方。请思考以下内容：
1. **关系的互动平衡**：回顾最后的交流。如果是你在等待对方的回应，再次主动是否会打破某种默契？如果是你在上次互动中意犹未尽，现在是否是开启新篇章的好时机？
2. **场景的适宜性**：当前的时间和氛围，是否适合分享你此刻的思绪？
3. **真实的表达欲望**：你是否真的有话想说，或者只是单纯地想感知对方的存在？

不要为了"发起话题"而生造内容。只有当你内心真实地产生了分享的欲望或关切时，才去触达对方。
</reflection_guidance>

<decision_execution>
请在你的内心深处做出决策：
{proactive_decision_instruction}
</decision_execution>
"""


# ─── 超时决策提示词 ────────────────────────────────────────────
DFC_NEO_FATUM_TIMEOUT_PROMPT = """<inner_response_to_silence>
【状态：等待回复中】
{timeout_situation}
</inner_response_to_silence>

<wait_guidance>
对方已经有一段时间没有回复了。
{timeout_guidance}

审视你当下的心情：你是感到失落、焦急，还是觉得这本身就是交流中自然的一部分？
你的下一步行为应当完全忠实于这种心情。不要机械地寻找话题，根据你当下的想法做出决定。
</wait_guidance>

<decision_instruction>
{decision_instructions}
</decision_instruction>
"""
