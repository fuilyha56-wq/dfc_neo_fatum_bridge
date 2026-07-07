"""记录用户习惯观察动作。

复刻自 neo_fatum_chatter.actions.record_habit，改 chatter_allow。
"""

from __future__ import annotations

from typing import Annotated

from src.app.plugin_system.api.log_api import get_logger
from src.app.plugin_system.base import BaseAction
from src.app.plugin_system.types import ChatType

logger = get_logger("dfc_neo_fatum_bridge.record_habit")


class RecordHabitAction(BaseAction):
    """记录一条用户习惯观察。"""

    action_name: str = "nfc_record_habit"
    action_description: str = (
        "记录你对对方习惯的观察，比如作息时间、出没规律、行为偏好等。"
        "这些记录会持久保存，以后可以通过 nfc_query_habits 查询。"
        "比如：「通常23点睡觉」「工作日早上9点上班」「周末下午喜欢打游戏」。"
    )
    chatter_allow: list[str] = ["default_chatter"]
    associated_types: list[str] = ["text"]
    chat_type: ChatType = ChatType.PRIVATE

    async def go_activate(self) -> bool:
        """私聊且插件启用时暴露。"""
        if str(self.chat_stream.chat_type) != ChatType.PRIVATE.value:
            return False
        from ..config import DFCNeoFatumBridgeConfig

        config = self.plugin.config
        if isinstance(config, DFCNeoFatumBridgeConfig):
            return bool(config.plugin.enabled)
        return True

    async def execute(
        self,
        habit_text: Annotated[
            str,
            "对对方习惯的描述，如「通常23点睡觉」「工作日早上9点上班」「周末下午喜欢打游戏」",
        ] = "",
        category: Annotated[
            str,
            "习惯分类标签，如 sleep/work/social/hobby/routine。留空则不分类。",
        ] = "",
        **_extra,
    ) -> tuple[bool, str]:
        """记录用户习惯观察。"""
        if _extra:
            logger.debug(f"忽略 record_habit 未知参数: {sorted(_extra.keys())}")

        if not habit_text or not habit_text.strip():
            return False, "习惯描述不能为空"

        from ..services.state_service import DFCNeoFatumStateService

        service = DFCNeoFatumStateService(plugin=self.plugin)
        return await service.record_habit(
            stream_id=self.chat_stream.stream_id,
            habit_text=habit_text,
            category=category,
        )
