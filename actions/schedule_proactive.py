"""ScheduleProactive 动作。

复刻自 neo_fatum_chatter.actions.schedule_proactive，仅改 chatter_allow
为 default_chatter。允许 LLM 预约下一次主动思考的时间。
"""

from __future__ import annotations

from typing import Annotated, ClassVar

from src.app.plugin_system.api.log_api import get_logger
from src.app.plugin_system.base import BaseAction
from src.app.plugin_system.types import ChatType

logger = get_logger("dfc_neo_fatum_bridge.schedule_proactive")

_BASE_DESCRIPTION = (
    "预约一个时间点，届时系统会主动唤醒你去发起新一轮对话。"
    "**新的预约会覆盖旧的预约；传 delay_minutes=0 可取消当前预约。**\n"
    "**预约不受勿扰时段限制**，即使是深夜或清晨设定的预约也会如期触发。\n"
    "delay_minutes=0 取消预约；其他值范围限制为 30~1440 分钟（30 分钟~24 小时）。\n\n"
    "**reason（必填）：**\n"
    "记录此刻的真实想法。可以是一件具体的事，也可以只是「那个时间想找 Ta 说说话」"
    "——怎么自然怎么写，重要的是让未来的你看到时能自然接上。取消预约时可留空。"
)


class ScheduleProactiveAction(BaseAction):
    """预约下一次主动思考时间。"""

    action_name: str = "schedule_proactive"
    action_description: str = _BASE_DESCRIPTION
    chatter_allow: list[str] = ["default_chatter"]
    associated_types: list[str] = ["text"]
    chat_type: ChatType = ChatType.PRIVATE

    _guidance: ClassVar[str] = ""

    _MIN_DELAY_MIN = 30
    _MAX_DELAY_MIN = 1440

    @classmethod
    def to_schema(cls) -> dict:  # type: ignore[override]
        """动态拼接 base 描述 + 可配置指导语生成 schema。"""
        schema = super().to_schema()
        guidance = cls._guidance
        if guidance:
            func = schema.get("function", {})
            func["description"] = _BASE_DESCRIPTION + "\n\n" + guidance
        return schema

    async def go_activate(self) -> bool:
        """根据配置决定是否暴露。"""
        if str(self.chat_stream.chat_type) != ChatType.PRIVATE.value:
            return False
        from ..config import DFCNeoFatumBridgeConfig

        config = self.plugin.config
        if isinstance(config, DFCNeoFatumBridgeConfig):
            return bool(config.plugin.enabled and config.proactive.enabled)
        return True

    async def execute(
        self,
        delay_minutes: Annotated[
            int,
            "多少分钟后发起主动思考。传 0 表示取消当前预约；其他值范围 30~1440（30 分钟~24 小时）。",
        ] = 30,
        reason: Annotated[
            str,
            "此刻的真实想法：可以是一件具体的事，也可以只是「那个时间想找 Ta 说说话」。"
            "取消预约时（delay_minutes=0）可留空。",
        ] = "",
        **_extra,
    ) -> tuple[bool, str]:
        """设置或取消主动思考预约。

        注意：本方法不写入 session，仅返回状态字符串供 LLM 感知。
        预约的实际写入由 DFCNeoFatumStateService 在决策提交阶段统一完成。
        """
        if _extra:
            logger.debug(f"忽略 schedule_proactive 未知参数: {sorted(_extra.keys())}")

        from ..domain.decision import ProactiveSchedule
        from ..services.state_service import DFCNeoFatumStateService

        schedule = ProactiveSchedule(
            delay_minutes=delay_minutes,
            reason=reason,
        )
        service = DFCNeoFatumStateService(plugin=self.plugin)
        return await service.apply_proactive_schedule(
            stream_id=self.chat_stream.stream_id,
            schedule=schedule,
        )
