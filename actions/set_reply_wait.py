"""设置 DFC 回复等待状态的 Action。

Bridge 专属：NFC 没有 set_reply_wait（NFC 通过 nfc_reply 的 max_wait_seconds
参数管理等待）。DFC 的 send_text 没有这个参数，所以需要独立 Action。

带 mood 参数：复用 NFC 的 mood_history 字段，记录 Bot 当前心情走向。
"""

from __future__ import annotations

from typing import Annotated

from src.app.plugin_system.api.log_api import get_logger
from src.app.plugin_system.base import BaseAction
from src.app.plugin_system.types import ChatType

from ..config import DFCNeoFatumBridgeConfig
from ..services.state_service import DFCNeoFatumStateService

logger = get_logger("dfc_neo_fatum_bridge.set_reply_wait")


class SetReplyWaitAction(BaseAction):
    """登记发完消息后的回复等待状态。"""

    action_name: str = "set_reply_wait"
    action_description: str = (
        "登记你发完消息后是否在等对方回复，并记录这一刻的内心思考与心情。"
        "thought 是必填项，用来保存你此刻等待或取消等待时的真实想法、心情、判断依据和后续打算。"
        "mood 记录你当下的心情关键词（如 relaxed/anxious/curious/indifferent），"
        "会进入心理活动轨迹，帮助你后续保持情绪连续性。"
        "期待对方很快回应时填一个短等待，例如你问了问题、聊得正起劲、或想维持当前聊天节奏。"
        "短等待通常可在 120 到 300 秒之间选择，不要死板使用固定数值；应根据实际聊天情境灵活调整时长。"
        "话题告一段落、已经告别、或对方不需要特别回什么时，把 seconds 设为 0，并在 thought 中说明原因。"
        "如果是想过一段时间再主动找对方，那应该使用 schedule_proactive，不是这个工具。"
        "本工具只记录心理等待理由和超时状态；如需让 DFC 控制流等待，可在同轮另行调用 pass_and_wait。"
    )
    chatter_allow: list[str] = ["default_chatter"]
    associated_types: list[str] = ["text"]
    chat_type: ChatType = ChatType.PRIVATE

    async def go_activate(self) -> bool:
        """根据配置和聊天类型决定是否暴露 Action。"""
        if str(self.chat_stream.chat_type) != ChatType.PRIVATE.value:
            return False
        config = self.plugin.config
        if isinstance(config, DFCNeoFatumBridgeConfig):
            return bool(config.plugin.enabled and config.wait.enabled)
        return True

    async def execute(
        self,
        seconds: Annotated[float, "你愿意等待对方回复的最长时间（秒）；0 表示不等待或取消当前等待。"],
        thought: Annotated[
            str,
            "内心思考：记录你此刻等待或取消等待时的真实想法、心情、判断依据和后续打算，可适当详细。",
        ],
        mood: Annotated[
            str,
            "当前心情关键词（如 relaxed/anxious/curious/indifferent/excited/calm）。留空则不记录。",
        ] = "",
        reason: Annotated[str, "等待理由：你为什么觉得此刻应该等对方一会儿。"] = "",
        expected_reaction: Annotated[str, "你期望对方接下来如何回应。"] = "",
    ) -> tuple[bool, str]:
        """设置回复等待状态。

        Args:
            seconds: 等待秒数，0 表示取消等待。
            thought: 内心思考。
            mood: 当前心情关键词。
            reason: 等待理由。
            expected_reaction: 期待对方回应。

        Returns:
            是否成功与结果说明。
        """
        service = DFCNeoFatumStateService(plugin=self.plugin)
        return await service.set_reply_wait(
            stream_id=self.chat_stream.stream_id,
            raw_seconds=seconds,
            reason=reason,
            expected_reaction=expected_reaction,
            thought=thought,
            mood=mood,
        )
