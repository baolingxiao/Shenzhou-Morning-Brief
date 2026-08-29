# 03_FEATURES

> 按用户可感知能力整理。当前语音只有 OpenAI Realtime 一条链路。

## 1) 文字聊天【已完成】

- 多轮中文对话、附件、状态反馈和工具调用。
- 入口：`src/components/boot/NeuralInterface.tsx`
- 链路：`src/hooks/useChat.ts` → `/api/chat` → `server/main.py`

## 2) 身份与用户资料【已完成】

- 登录、注册、会话令牌和角色权限。
- 用户显示名和模型密钥可选配置。
- `style_prompt` 目前不注入文字或语音模型，等待统一性格方案。

## 3) 记忆宫殿【已完成】

- 短期对话记忆、中期汇总、长期知识文件和向量检索。
- 开发者面板支持查看、标记、删除和维护。
- 入口：`neuralpal/memory/`、`src/components/memory/`

## 4) OpenAI Realtime 语音【已完成】

- 网页：通过 `/api/realtime/session` 获取临时密钥，再用 WebRTC 直连 Realtime。
- 入口：`server/realtime_service.py`、`src/hooks/useRealtimeVoice.ts`
- 已下线：独立 STT、TTS、文字朗读、传统连续语音、唤醒词、WAV 回复和录音上传。

## 5) 晨间新闻播客【已完成】

- 带出处的新闻素材先保存，豆包 Pro 按 450–600 字晨报主编规范写成 3–5 段自然中文稿；每条都同时交代事件与“所以呢”，关键事实和数字不得脱离素材。
- 新闻发现同时使用 RSS、Bluesky、Hacker News，以及**可选的** X。X 需要在首页 API 配置里填写 OAuth 凭证后再连接账号；不配置时晨报照常可用。社交账号必须通过实时 10,000 粉丝门槛和互动门槛并链接外部原文；Hacker News 使用独立的 100 分社区门槛。候选充足时最终三条为两条社交发现加一条媒体事实锚点。
- 稿件保存前会拒绝无来源数字、按新闻数量报幕的开场，以及买入、卖出、加减仓、持有或布局资产等投资动作建议；旧规则稿不会继续显示为可播放内容。
- 点击播放后使用同一 OpenAI Realtime 模型和音色，不使用浏览器系统朗读。
- 麦克风默认待命；用户可在播报中直接开口打断并追问，WebRTC 自动丢弃尚未听到的音频。
- 追问中的事实只允许使用当前晨报的来源记录；主编的常识性影响判断必须明确与来源事实区分，来源没有提供的细节必须说明未知。
- 全文结束后 Realtime 单独进行一次兴趣回访；用户可直接说今天满意的领域、明天想多听或以后想少听的主题，也可在页面快捷点选。
- 新闻正文播完后才开启独立的“每日新闻回访”；固定问题只问一次，麦克风继续保持等待。首条语音回答被强制送入受限的新闻偏好函数，识别出的主题会即时点亮页面，后端验证并保存成功后才允许口头确认。
- 回访支持科技、财经、国际、政治、健康、旅游、美食、科学、体育、文化、教育、环境、创业共 13 个真实新闻领域；请求主题在下一份晨报中获得一天强优先，之后只保留较弱的长期兴趣信号。
- 入口：`neuralpal/proactive/podcast.py`、`neuralpal/proactive/morning_brief.py`、`server/realtime_prompt.py`、`src/components/life/NewsPodcastPlayer.tsx`

## 6) 日程、任务与计时器【已完成】

- 日程查看、创建、重复规则、Google Calendar 同步、任务工作台和计时器。
- 文字聊天会读取相关上下文。
- 入口：`neuralpal/calendar/`、`neuralpal/schedule/`、`server/schedule_chat_context.py`

## 7) Life Loop 与世界上下文【已完成】

- Today、Missions、Open Loops、World State、主动触达和归档。
- 它处理真实任务和外部上下文，不构造虚拟陪伴生活。

## 8) AI Agent 电脑代办【已完成】

- proposal → confirm → execute → result。
- 风险门控只依据动作、资源和用户授权，不使用亲密度或角色关系。
- 入口：`neuralpal/tools/agent/`、`neuralpal/agent_loop/`

## 9) Trace 与审计【已完成】

- 记录请求路由、模型、记忆、耗时、错误与最终文本。
- 已移除旧 TTS 专属 trace 字段。

## 10) PWA 与 macOS 权限【已完成】

- PWA 安装、更新提示、辅助功能和屏幕录制授权引导。

## 已正式下线（2026-08-26）

- Trust Points、亲密度、Charm、关系阶段。
- MBTI、角色调参、首次角色开场、结尾签名和多层人格提示词。
- 工作/陪伴/加班模式及其 UI/API。
- 虚拟陪伴生活和 CPC 关系画像。
- 传统 STT/TTS、文字朗读、语音输入、唤醒词和第二语音模型。

下线能力不得作为 Realtime 的回退路径恢复；需要扩展时只扩展现有 Realtime 链路。
