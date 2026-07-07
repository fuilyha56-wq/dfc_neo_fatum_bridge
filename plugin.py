"""DFC Neo-Fatum Bridge 插件入口。

插件以旁路形式增强 default_chatter 的私聊体验：提供心理活动记录、
回复等待（含 mood）、预约思考、用户画像（习惯/活跃时段）、主动触发
（三级判定）、历史压缩等能力。

不修改框架源码，也不修改 default_chatter 与 neo_fatum_chatter 的实现。
"""

from __future__ import annotations

from src.app.plugin_system.api.action_api import clear_schema_cache
from src.app.plugin_system.api.log_api import get_logger
from src.app.plugin_system.base import BasePlugin, register_plugin

from .actions.query_activity_pattern import QueryActivityPatternAction
from .actions.query_habits import QueryHabitsAction
from .actions.record_habit import RecordHabitAction
from .actions.schedule_proactive import ScheduleProactiveAction
from .actions.set_reply_wait import SetReplyWaitAction
from .config import DFCNeoFatumBridgeConfig
from .handlers.message_observer import DFCNeoFatumMessageObserver
from .handlers.prompt_state_injector import DFCNeoFatumPromptStateInjector
from .persistence.session_store import NFCSessionStore
from .scheduler import DFCNeoFatumScheduler
from .services.state_service import DFCNeoFatumStateService

logger = get_logger("dfc_neo_fatum_bridge.plugin")


@register_plugin
class DFCNeoFatumBridgePlugin(BasePlugin):
    """DefaultChatter Neo-Fatum 心理增强桥接插件。"""

    plugin_name: str = "dfc_neo_fatum_bridge"
    plugin_description: str = (
        "为 default_chatter 提供 Neo-Fatum 风格的私聊心理状态、用户画像、"
        "主动触发与历史压缩"
    )
    plugin_version: str = "1.0.0"
    plugin_author: str = "Lycoris radiata"

    configs: list[type] = [DFCNeoFatumBridgeConfig]
    dependent_components: list[str] = ["default_chatter:chatter:default_chatter"]

    session_store: NFCSessionStore
    scheduler: DFCNeoFatumScheduler

    def __init__(self, config: object | None = None) -> None:
        """初始化插件实例。"""
        super().__init__(config)  # type: ignore[arg-type]
        effective_config = self.get_config()
        self.session_store = NFCSessionStore(
            max_log_entries=effective_config.prompt.max_log_entries,
            storage_dir="data/dfc_neo_fatum_bridge/sessions",
        )
        self.scheduler = DFCNeoFatumScheduler(effective_config, self.session_store)
        self._sync_action_descriptions(effective_config)

    def get_config(self) -> DFCNeoFatumBridgeConfig:
        """获取有效配置对象。"""
        if isinstance(self.config, DFCNeoFatumBridgeConfig):
            return self.config
        return DFCNeoFatumBridgeConfig()

    def get_components(self) -> list[type]:
        """返回插件包含的组件类。"""
        config = self.get_config()
        if not config.plugin.enabled:
            logger.info("dfc_neo_fatum_bridge 已在配置中禁用")
            return []

        return [
            SetReplyWaitAction,
            ScheduleProactiveAction,
            RecordHabitAction,
            QueryHabitsAction,
            QueryActivityPatternAction,
            DFCNeoFatumPromptStateInjector,
            DFCNeoFatumMessageObserver,
            DFCNeoFatumStateService,
        ]

    async def on_plugin_loaded(self) -> None:
        """插件加载后：注册提示词、刷新 Action 文案、启动调度检查。"""
        config = self.get_config()
        if not config.plugin.enabled:
            return

        # 注册 proactive + timeout 提示词模板
        from .prompts.modules import register_dfc_neo_fatum_prompts

        register_dfc_neo_fatum_prompts()
        logger.info("DFC Neo-Fatum Bridge 提示词模板已注册")

        self._sync_action_descriptions(config)

        # 延迟启动调度器，等框架 Scheduler 就绪
        from src.kernel.concurrency import get_task_manager

        get_task_manager().create_task(
            self._delayed_scheduler_start(),
            name="dfc_neo_fatum_bridge_scheduler_init",
            daemon=True,
        )

    async def _delayed_scheduler_start(self) -> None:
        """延迟启动调度器，等待框架 Scheduler 就绪（最多 30 秒）。"""
        import asyncio

        from src.kernel.scheduler import get_unified_scheduler

        for _ in range(30):
            await asyncio.sleep(1.0)
            try:
                scheduler = get_unified_scheduler()
                if getattr(scheduler, "_running", False):
                    await self.scheduler.start()
                    return
            except Exception:
                continue
        logger.warning("等待调度器启动超时(30s)，放弃注册后台任务")

    def _sync_action_descriptions(self, config: DFCNeoFatumBridgeConfig) -> None:
        """把配置中的工具提示词同步到 Action 类描述并清理 schema 缓存。"""
        SetReplyWaitAction.action_description = config.action_prompt.set_reply_wait_description

        schedule_parts = [config.action_prompt.schedule_proactive_description.strip()]
        guidance = config.action_prompt.schedule_guidance.strip()
        if guidance:
            schedule_parts.append(guidance)
        ScheduleProactiveAction.action_description = "\n\n".join(
            part for part in schedule_parts if part
        )
        ScheduleProactiveAction._guidance = guidance

        clear_schema_cache("dfc_neo_fatum_bridge:action:set_reply_wait")
        clear_schema_cache("dfc_neo_fatum_bridge:action:schedule_proactive")

    async def on_plugin_unloaded(self) -> None:
        """插件卸载时移除调度任务。"""
        await self.scheduler.stop()
