# 04_USER_GUIDE

面向第一次使用网站版 Morning Brief 的人。

## 1. 安装

需要 Python 3.11+ 和 Node.js 20+。

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cd source && npm install && cd ..
cp .env.example .env
```

## 2. 启动

```bash
./scripts/start-backend.sh
# 另一个终端
cd source && npm run dev
```

打开 http://127.0.0.1:5190

## 3. 第一次配置

在首页「API 配置」填写：

1. 豆包 API Key，用于中文晨报稿
2. OpenAI API Key，用于语音播报
3. X 可以留空。想用关注时间线时，按页面上的步骤去 [X Developer Portal](https://developer.x.com/en/portal/dashboard) 创建应用，把 Client ID / Secret 填进同一页，保存后再到 Morning Brief「起床设置」点「连接 X」

保存后密钥写入本机 `.env`，页面只显示掩码。

## 4. 使用晨报

1. 点「生成今晨简报」
2. 点「生成并播放今日播客」
3. 播报中途可以说话打断追问
4. 播完后回答每天的兴趣回访，或在页面点选主题
