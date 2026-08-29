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

打开 http://127.0.0.1:5190 ，无需登录。点「生成今晨简报」就能用。

语音播报或中文稿再展开首页「API 配置」填写豆包 / OpenAI。X 可以一直留空。

## 3. 使用晨报

1. 点「生成今晨简报」
2. 点「生成并播放今日播客」
3. 播报中途可以说话打断追问
4. 播完后回答每天的兴趣回访，或在页面点选主题
