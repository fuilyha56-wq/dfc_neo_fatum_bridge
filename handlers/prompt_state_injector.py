"""DFC Neo-Fatum Bridge Prompt 状态注入处理器。

监听 on_prompt_build 事件，在 default_chatter 构建 user prompt 时把
NFCSession 维护的私聊运行状态注入到 ``values["extra"]``。

注入策略采用"合并到单一 USER payload"模式（prefix cache 友好）：
- 优先追加到 ``values["extra_payloads"]`` 列表（结构化）
- 兼容回退：若框架不支持 extra_payloads，则追加到 ``values["extra"]`` 字符串
"""

from __future__ import annotations

from typing import Any

from src.app.plugin_system.api.event_api import EventDecision
from src.app.plugin_system.api.log_api import get_logger
from src.app.plugin_system.api.stream_api import get_stream_info
from src.app.plugin_system.base import BaseEventHandler

from ..config import DFCNeoFatumBridgeConfig
from ..services.state_service import DFCNeoFatumStateService

logger = get_logger("dfc_neo_fatum_bridge.prompt")


class DFCNeoFatumPromptStateInjector(BaseEventHandler):
    """向 DFC user prompt 注入私聊运行状态。"""

    handler_name: str = "dfc_neo_fatum_prompt_state_injector"
    handler_description: str = "在 default_chatter user prompt 中注入 DFC Neo-Fatum Bridge 运行状态"
    weight: int = 12
    intercept_message: bool = False
    init_subscribe: list[str] = ["on_prompt_build"]

    def get_config(self) -> DFCNeoFatumBridgeConfig:
        """获取插件配置。"""
        return self.plugin.get_config()  # type: ignore[attr-defined]

    async def execute(
        self,
        event_name: str,
        params: dict[str, Any],
    ) -> tuple[EventDecision, dict[str, Any]]:
        """处理 prompt 构建事件。"""
        _ = event_name
        config = self.get_config()
        if not config.plugin.enabled or not config.plugin.enable_prompt_state_injection:
            return EventDecision.SUCCESS, params

        if str(params.get("name", "")) != config.plugin.target_prompt:
            return EventDecision.SUCCESS, params

        values = params.get("values")
        if not isinstance(values, dict):
            return EventDecision.SUCCESS, params

        stream_id = str(values.get("stream_id", ""))
        if not stream_id:
            return EventDecision.SUCCESS, params

        if config.plugin.private_only:
            try:
                stream_info = await get_stream_info(stream_id)
            except Exception as exc:
                logger.debug(f"获取 stream_info 失败 stream={stream_id[:8]}: {exc}")
                return EventDecision.SUCCESS, params
            if not stream_info or str(stream_info.get("chat_type", "")) != "private":
                return EventDecision.SUCCESS, params

        service = DFCNeoFatumStateService(plugin=self.plugin)
        injected = await service.render_prompt_state(stream_id)
        if not injected:
            return EventDecision.SUCCESS, params

        # 优先结构化 payload（prefix cache 友好）
        extra_payloads = values.get("extra_payloads")
        if isinstance(extra_payloads, list):
            extra_payloads.append({
                "scope": "turn",
                "owner": "notice",
                "content": injected,
            })
            values["extra_payloads"] = extra_payloads
        else:
            # 兼容回退：追加到 extra 字符串
            existing = str(values.get("extra", "") or "")
            values["extra"] = (
                existing + "\n\n" + injected if existing else injected
            )

        params["values"] = values

        if config.plugin.debug_log:
            logger.info(
                f"已向 DFC prompt 注入状态 stream={stream_id[:8]} len={len(injected)}"
            )

        return EventDecision.SUCCESS, params
