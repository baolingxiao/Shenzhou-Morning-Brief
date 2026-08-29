# 功能注册表（施工前必读）

> 这是当前产品能力的权威库存。新增、替换或停用能力时，须在同一次改动中更新本文件。状态为 `retired` 的条目仅用于迁移记录，不能恢复成并行链路。

## 状态

| 状态 | 含义 |
| --- | --- |
| `active` | 当前产品主路径，修改时优先复用。 |
| `available` | 已保留但并非默认触发。 |
| `retired` | 已正式下线，并写明替代项与日期。 |

## 当前能力

| 模块 / 关键词 | 状态 | 用户可见行为 | 主要入口 | 验证 / 注意事项 |
| --- | --- | --- | --- | --- |
| 网页文字聊天 | `active` | 中文多轮聊天、附件、记忆和工具调用。 | `server/main.py`、`src/hooks/useChat.ts`、`src/hooks/useChatWithVoice.ts` | 文字链路独立保留，不经过语音模型。 |
| 网页 Realtime 语音 | `active` | 浏览器通过 WebRTC 与 OpenAI Realtime 实时听说，可中断回复。 | `server/realtime_service.py`、`server/realtime_prompt.py`、`src/hooks/useRealtimeVoice.ts` | 唯一网页语音链路。 |
| 首页 API 配置 | `active` | 在网站首页填写与 `.env.example` 一致的密钥和可选 X 凭证。 | `src/components/life/SetupPanel.tsx`、`server/setup_routes.py` | 密钥只写入本机 `.env`，接口只回传掩码。 |
| Realtime 统一配置 | `active` | 网页使用 `gpt-realtime-2.1` 与首页配置的音色。 | `.env.example`、首页 API 配置、`neuralpal/config/settings.py`、`server/realtime_prompt.py` | 常驻模式每 55 分钟自动续接；麦克风可独立开关。 |
| 晨间新闻播客 | `active` | 带出处素材由豆包 Pro 按 450–600 字晨报主编规范整理，OpenAI Realtime 负责播报；用户可打断追问。全文结束后进入独立的每日新闻回访，Realtime 持续等待回答，并把语音识别出的主题同步点亮到页面。13 个可选领域会在保存成功后用于次日选题排序。 | `neuralpal/proactive/podcast.py`、`neuralpal/proactive/morning_brief.py`、`neuralpal/proactive/news_topics.py`、`server/realtime_prompt.py`、`src/components/life/NewsPodcastPlayer.tsx` | 关键事实不得脱离素材；回访首条回答必须调用受限偏好函数，后端成功回执前不得声称已保存。 |
| 日程、任务与计时器 | `active` | 查看与管理日程、任务和提醒；聊天可读取相关上下文。 | `server/schedule_routes.py`、`server/schedule_chat_context.py`、`neuralpal/calendar/`、`src/components/schedule/` | 语音架构精简不删除这些业务能力。 |
| 记忆宫殿 | `active` | 保存、检索、维护并查看短中长期记忆。 | `neuralpal/memory/`、`server/memory_routes.py`、`src/components/memory/` | 记忆只提供事实上下文，不再注入关系阶段或人格表演规则。 |
| Agent 与电脑代办 | `available` | 先提出动作，按确定性风险规则决定是否需要确认。 | `neuralpal/tools/agent/`、`neuralpal/agent_loop/`、`server/agent_loop_routes.py` | 亲密度不参与权限判断。 |
| 登录、账号与可选用户资料 | `active` | 登录、注册、角色权限、可选显示名与模型密钥配置。 | `server/auth.py`、`server/user_persona.py`、`src/hooks/useUserPersona.ts` | 已有 `style_prompt` 数据暂时保留但不注入模型，等待后续统一决定。 |
| Life Loop / 世界上下文 | `active` | Today、Missions、Open Loops、世界状态同步和主动触达。 | `neuralpal/life_loop/`、`neuralpal/shenzhou/`、`src/components/life/` | 属于任务和上下文能力，不等于虚拟陪伴生活设定。 |
| Trace 与审计 | `active` | 记录路由、模型、记忆、耗时、错误和最终文本。 | `neuralpal/trace/`、`server/trace_routes.py`、`src/lib/executionTrace.ts` | 已移除旧 TTS 专属字段。 |
| PWA 与系统权限 | `available` | 安装、更新提示、macOS 权限检测与授权引导。 | `src/hooks/usePwaInstall.ts`、`src/hooks/usePwaUpdate.ts`、`src/components/system/` | 系统授权与语音模型无关。 |

## 正式下线记录

| 能力 | 状态 | 替代与原因 | 迁移日期 | 验证 |
| --- | --- | --- | --- | --- |
| 传统 STT → 文字聊天 → TTS、独立语音输入、文字朗读 | `retired` | 统一替换为 OpenAI Realtime，避免并行模型、重复提示词和额外延迟。 | 2026-08-26 | 后端与前端完整测试、前端生产构建通过。 |
| 网页/Box3 唤醒词、本地 VAD、录音上传、WAV 回复、断点上传 | `retired` | 网页与 Box3 改为常驻 Realtime，统一使用 OpenAI 服务端 VAD。 | 2026-08-26 | Box3 Realtime 协议测试与真实 ESP-IDF 编译通过。 |
| ElevenLabs、本地 Whisper、独立 OpenAI STT、传统 TTS/STT 配置 | `retired` | 只保留 `OPENAI_API_KEY` 与 Realtime 模型/音色配置。 | 2026-08-26 | 依赖、配置、服务、接口和调用端均已删除。 |
| Trust Points、亲密度、Charm、关系阶段 | `retired` | 不再影响回复、主动触达或权限；权限只看动作风险和用户授权。 | 2026-08-26 | 后端、界面、数据模型、路由和测试均已移除。 |
| MBTI、角色调参、首次角色开场、签名和重复人格 Prompt | `retired` | 统一替换为一份用户确认的女性伴侣性格/回复语气规则。 | 2026-08-26 | Realtime 与文字聊天共用 `SHENZHOU_PERSONALITY_V1`。 |
| 工作/陪伴/加班模式及加班亲密度成本 | `retired` | 日程仍负责时间和任务，不再改变人格、回复长度或工具权限。 | 2026-08-26 | 状态模块、API、UI 与测试均已删除。 |
| BOX-3 固件与设备桥 | `retired` | 开源包只保留网站。设备 Realtime 桥、固件和 BOX-3 环境变量已删除。 | 2026-08-29 | 仓库内不再包含 `firmware/box3` 与 `box3_*.py`。 |

## 施工规则

1. 语音需求默认扩展现有 Realtime 链路，不得新建 STT、TTS 或第二个语音模型。
2. 性格与回复语气只能在用户确认后加入统一提示词，不能从旧 MBTI、亲密度或生活设定恢复。
3. Box3 协议变化必须同时验证后端桥接、固件编译和真实设备刷机结果。
4. 日程、任务、记忆、权限等业务能力应独立演进，不与关系分数或虚构角色状态耦合。
