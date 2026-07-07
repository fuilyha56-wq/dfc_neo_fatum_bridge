# dfc_neo_fatum_bridge

适用于 DFC (default_chatter) 的 NFC (Neo-Fatum Chatter) 桥接器，给 DFC 提供 NFC 的私聊心理增强能力喵（

为不愿切换到完整 NFC Chatter 的用户提供旁路注入方案：保留 DFC 的所有原生行为，仅在私聊场景下追加心理状态、用户画像、主动触发与历史压缩等能力。**不修改 DFC / NFC / 框架源码**，纯事件钩子 + Action 注册的零侵入桥接。

## 特性

- **心理活动流**：记录每轮 user/bot 消息与内心思考，按时间交织形成叙事
- **情绪轨迹**：`set_reply_wait` 带 `mood` 参数，维护 `mood_history` 走向
- **用户画像**：`record_habit` / `query_habits` / `query_activity_pattern`（DB 统计 24h 活跃分布）
- **三级主动触发**：勿扰时段 + 活跃度惩罚（外部 Service + 内置 fallback）+ 概率衰减
- **富上下文唤醒**：主动触发时注入近期活动摘要 + 预约理由，让 DFC 自然接上
- **异步历史压缩**：每 N 轮触发压缩，覆盖最近 3 天，第一人称书写摘要
- **prefix cache 友好**：状态注入走 `extra_payloads` 结构化路径（fallback 到 `extra` 字符串）
- **三阶段超时引导**：首次超时引导思考 → 中间警示 → 达到上限强制结束
- **预约思考**：`schedule_proactive` 预约 30~1440 分钟后的主动联系

## 安装

```bash
mpdt market install dfc_neo_fatum_bridge
```

或在 `config/plugins/dfc_neo_fatum_bridge/config.toml` 启用后重启框架。

## 依赖

- `default_chatter`（DFC）— 桥接目标
- 不依赖 `neo_fatum_chatter` 包 — 完全独立实现，可与 NFC 共存于不同 stream

## 配置

配置文件路径：`config/plugins/dfc_neo_fatum_bridge/config.toml`

| 段 | 关键字段 | 默认值 |
|---|---|---|
| `[plugin]` | `enabled` / `private_only` / `target_prompt` / `enable_prompt_state_injection` | `true` / `true` / `default_chatter_user_prompt` / `true` |
| `[wait]` | `min_seconds` / `max_seconds` / `max_consecutive_timeouts` / 三段 `timeout_stage_N_prompt` | `10` / `600` / `3` |
| `[proactive]` | `silence_threshold` / `trigger_probability` / `quiet_hours_start/end` / `schedule_min/max_minutes` / `wake_cold_stream` / `activity_service_signature` | `7200` / `0.3` / `23:00`/`07:00` / `30`/`1440` / `true` / 空 |
| `[prompt]` | `max_log_entries` / `inject_recent_entries` / `summary_enabled` / `compress_every_n_rounds` / `compress_days_window` / `compress_model_task` | `50` / `6` / `true` / `50` / `3.0` / `actor` |
| `[action_prompt]` | `set_reply_wait_description` / `schedule_proactive_description` / `schedule_guidance` | 内置默认文案 |
| `[state_prompt]` / `[wake_prompt]` | 注入块标题与触发消息模板 | 内置默认文案 |

## Actions

| Action | 参数 | 用途 |
|---|---|---|
| `set_reply_wait` | `seconds`, `thought`(必填), `mood`, `reason`, `expected_reaction` | 登记发完消息后是否在等回复，记录心情 |
| `schedule_proactive` | `delay_minutes`, `reason` | 预约未来主动思考（0 取消） |
| `nfc_record_habit` | `habit_text`, `category` | 记录用户习惯观察 |
| `nfc_query_habits` | `category`(可选) | 查询已记录的习惯 |
| `nfc_query_activity_pattern` | `days`, `include_weekday_breakdown` | 从 DB 统计用户消息活跃时段 |

所有 Actions 仅在私聊（`ChatType.PRIVATE`）中暴露，且仅对 `default_chatter` 可见。

## 工作机制

```
用户发私聊消息
  → DFCNeoFatumMessageObserver 监听 ON_MESSAGE_RECEIVED
    → session.add_user_message（更新 activity_hours、mental_log、清除等待状态）
  → DFC 框架触发 on_prompt_build
    → DFCNeoFatumPromptStateInjector: 渲染状态文本块
      追加到 values["extra_payloads"]（prefix cache 友好）
  → DFC (LLM) 生成回复，可选调用 set_reply_wait / schedule_proactive / ...
  → DFCNeoFatumMessageObserver 监听 ON_MESSAGE_SENT
    → session.add_bot_planning

调度器（每 60s）
  → ProactiveThinker 三级触发判定
  → 满足条件 → proactive_wake.wake_stream()
    → 构造富上下文（recent_activity + scheduled_reason + build_proactive_context）
    → 注入 unread_message → 冷启动 / 唤醒流循环
  → DFC 被唤醒处理系统消息，看到当前状态（心理叙事、心情走向、超时阶段等）

每 N 轮（默认 50）
  → SummaryService 触发异步压缩
  → compressor.py 从 DB 读取时间窗口消息
  → 用 DFC 的 build_system_prompt 作为人设来源生成第一人称摘要
  → 热替换 session.history_summary
```

## 存储

- 路径：`data/dfc_neo_fatum_bridge/sessions/`
- 与 NFC 数据完全隔离（NFC 用 `data/neo_fatum_chatter/sessions/`）
- per-stream `asyncio.Lock` 串行化读写
- 原子写入索引文件（临时文件 + rename）

## 与其他插件的关系

| 插件 | 关系 |
|---|---|
| `default_chatter` | 依赖目标，提供 chatter 路由 |
| `neo_fatum_chatter` | 可共存于不同 stream，不互相依赖 |
| `dfc_kokoro_bridge` | 可共存（注入内容不冲突），但功能重叠 |

## 范围

仅私聊（`ChatType.PRIVATE`）。群聊场景需要不同的心理建模，建议另起 `dfc_group_bridge`。

## License

AGPL-v3.0
