# Shenzhou Morning Brief

本地可运行的中文晨报网站。它会从出版社 RSS、Bluesky、Hacker News 收集带外部原文的新闻，用豆包写成 450–600 字中文口语稿，再用 OpenAI Realtime 在浏览器里播报。**X（原推特）是可选项**，不配置也能用。

这是网站版。硬件 BOX-3 相关能力已经从这个开源包里移除。

## 快速开始

需要 Python 3.11+ 和 Node.js 20+。

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

cd source
npm install
cd ..
```

复制配置模板，或直接打开网站在首页填写同样的字段：

```bash
cp .env.example .env
```

启动：

```bash
# 终端 1：后端
chmod +x scripts/start-backend.sh
./scripts/start-backend.sh

# 终端 2：前端
cd source && npm run dev
```

然后打开 [http://127.0.0.1:5190](http://127.0.0.1:5190)。

## 首页 API 配置

首页顶部的「API 配置」与 `.env.example` 字段一致。保存后写入本机 `.env`，密钥不会完整回显到浏览器。

| 分组 | 做什么 | 是否必须 |
| --- | --- | --- |
| 豆包 | 把真实新闻写成中文晨报 | 生成播客稿时必须 |
| OpenAI Realtime | 浏览器语音播报和追问 | 播放时必须 |
| 社交发现 | Bluesky / Hacker News 门槛 | 否，默认即可 |
| X（原推特） | 读取你关注的大号时间线 | **可选** |
| 定时晨报 | 允许到点生成 | 否，仍可手动生成 |

密钥申请：

- 豆包： [火山引擎方舟控制台](https://console.volcengine.com/ark)
- OpenAI： [OpenAI API keys](https://platform.openai.com/api-keys)
- X： [X Developer Portal](https://developer.x.com/en/portal/dashboard)

改后端端口后需要重启 `scripts/start-backend.sh`。

## 为什么 X 是可选的，以及怎么配

不配 X 时，晨报继续使用 BBC / NYT 等 RSS、Bluesky 和 Hacker News。

配上 X 的好处：

- 读取**你自己关注的账号**时间线，而不是公共搜索噪音
- 旅游、商业等实时热点更稳
- 只申请读权限，不会发帖
- 入选内容仍必须有外部原文，且粉丝数达到门槛（默认 1 万）

配置步骤：

1. 在首页「API 配置」展开 X 分组，或直接编辑 `.env`
2. 到 [X Developer Portal](https://developer.x.com/en/portal/dashboard) 创建 Project / App
3. User authentication settings 启用 OAuth 2.0，类型选 Web App，权限选 Read
4. Callback URI 填 `http://127.0.0.1:8766/api/x/oauth/callback`（端口必须和后端一致）
5. 把 Client ID 和 Client Secret 填进首页并保存
6. 到 Morning Brief 的「起床设置」里点「连接 X」，在弹出窗口完成只读授权

## 行为边界

1. 社交内容只用于发现热度，事实仍以外部原文为准。
2. 中文稿由豆包生成，并拒绝无来源事实、禁止结构和残留英文字母。
3. 语音只有 OpenAI Realtime，没有并行的 STT/TTS。
4. 新闻偏好只有在执行回执为 `SUCCESS` 后才会保存。
5. 没有通过筛选的新闻时，不会编造故事。

唤醒音频需要你自己提供，见 `WAKE_AUDIO.md`。
