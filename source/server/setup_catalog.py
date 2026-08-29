"""Field catalog for the homepage API setup page.

The keys, labels, and defaults stay aligned with the repository `.env.example`.
Secrets are never returned in full by the setup API.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


FieldType = Literal["text", "password", "boolean", "number", "select"]
FieldGroup = Literal["local", "doubao", "openai", "social", "x", "scheduler"]


class SetupFieldSpec(BaseModel):
    key: str
    label: str
    group: FieldGroup
    type: FieldType
    required: bool = False
    optional: bool = False
    help: str = ""
    placeholder: str = ""
    docs_url: str = ""
    options: list[dict[str, str]] = Field(default_factory=list)
    min_value: float | None = None
    max_value: float | None = None
    step: float | None = None
    secret: bool = False


SETUP_GROUPS: tuple[dict[str, str], ...] = (
    {
        "id": "local",
        "title": "本地服务",
        "summary": "网站后端端口和显示时区。改端口后需要重启服务，并同步更新 X 回调地址。",
    },
    {
        "id": "doubao",
        "title": "中文主编 · 豆包",
        "summary": "用来把真实新闻素材写成 450–600 字中文晨报。没有这项密钥时，网站仍可检索新闻，但不会生成可播放的中文稿。",
    },
    {
        "id": "openai",
        "title": "语音播报 · OpenAI Realtime",
        "summary": "浏览器通过临时密钥连接 OpenAI Realtime。真实 API Key 只保存在本机，不会发给前端。",
    },
    {
        "id": "social",
        "title": "社交发现",
        "summary": "Bluesky 和 Hacker News 默认无需密钥。这里只调整门槛；X 在下一栏单独、可选配置。",
    },
    {
        "id": "x",
        "title": "X（原推特）· 可选",
        "summary": "不配置也能用。配上后可以读取你关注的大号时间线，旅游和商业等实时热点会更稳。",
    },
    {
        "id": "scheduler",
        "title": "定时晨报",
        "summary": "浏览器唤醒由首页按钮武装，不需要额外密钥。这两项控制后端是否允许定时生成。",
    },
)

SETUP_FIELDS: tuple[SetupFieldSpec, ...] = (
    SetupFieldSpec(
        key="NEURALPAL_BACKEND_PORT",
        label="后端端口",
        group="local",
        type="number",
        placeholder="8766",
        min_value=1,
        max_value=65535,
        step=1,
        help="默认 8766。前端开发服务器会把 /api 代理到这个端口。",
    ),
    SetupFieldSpec(
        key="SHENZHOU_ENV",
        label="运行环境",
        group="local",
        type="select",
        options=[
            {"value": "local", "label": "local"},
            {"value": "development", "label": "development"},
            {"value": "test", "label": "test"},
            {"value": "staging", "label": "staging"},
            {"value": "production", "label": "production"},
        ],
        help="个人使用保持 local 即可。",
    ),
    SetupFieldSpec(
        key="SHENZHOU_TIMEZONE",
        label="时区",
        group="local",
        type="text",
        placeholder="America/New_York",
        help="IANA 时区，例如 America/New_York 或 Asia/Shanghai。需要和电脑系统时区一致，武装唤醒才会生效。",
    ),
    SetupFieldSpec(
        key="NEURALPAL_LLM_PROVIDER",
        label="文字模型提供商",
        group="doubao",
        type="select",
        required=True,
        options=[{"value": "doubao", "label": "doubao"}],
        help="晨报中文稿只使用豆包。",
    ),
    SetupFieldSpec(
        key="DOUBAO_API_KEY",
        label="豆包 API Key",
        group="doubao",
        type="password",
        required=True,
        secret=True,
        placeholder="在火山引擎控制台创建",
        docs_url="https://console.volcengine.com/ark",
        help="火山引擎方舟（豆包）密钥。用于中文主编和事实核查。",
    ),
    SetupFieldSpec(
        key="DOUBAO_BASE_URL",
        label="豆包接口地址",
        group="doubao",
        type="text",
        placeholder="https://ark.cn-beijing.volces.com/api/v3",
        help="OpenAI 兼容接口地址，一般不用改。",
    ),
    SetupFieldSpec(
        key="DOUBAO_MODEL_PRO",
        label="豆包 Pro 模型",
        group="doubao",
        type="text",
        placeholder="doubao-seed-2-0-pro-260215",
        help="生成 450–600 字中文晨报的主模型。",
    ),
    SetupFieldSpec(
        key="DOUBAO_MODEL_LITE",
        label="豆包 Lite 模型",
        group="doubao",
        type="text",
        placeholder="doubao-seed-2-0-lite-260215",
        help="独立事实核查用的轻量模型。",
    ),
    SetupFieldSpec(
        key="OPENAI_API_KEY",
        label="OpenAI API Key",
        group="openai",
        type="password",
        required=True,
        secret=True,
        placeholder="sk-...",
        docs_url="https://platform.openai.com/api-keys",
        help="只用于签发 Realtime 临时密钥。浏览器拿不到这把真实 Key。",
    ),
    SetupFieldSpec(
        key="OPENAI_REALTIME_MODEL",
        label="Realtime 模型",
        group="openai",
        type="text",
        placeholder="gpt-realtime-2.1",
    ),
    SetupFieldSpec(
        key="OPENAI_REALTIME_VOICE",
        label="Realtime 音色",
        group="openai",
        type="text",
        placeholder="marin",
        help="例如 marin。改完后新的语音会话才会生效。",
    ),
    SetupFieldSpec(
        key="OPENAI_REALTIME_SPEED",
        label="语速",
        group="openai",
        type="number",
        min_value=0.25,
        max_value=1.5,
        step=0.05,
        help="1.0 为默认语速，范围 0.25–1.5。",
    ),
    SetupFieldSpec(
        key="OPENAI_REALTIME_RENEW_AFTER_SECONDS",
        label="会话续期秒数",
        group="openai",
        type="number",
        min_value=300,
        max_value=3540,
        step=60,
        help="长会话在过期前自动续接。默认 3300 秒。",
    ),
    SetupFieldSpec(
        key="SHENZHOU_NEWS_SOCIAL_ENABLED",
        label="启用社交发现",
        group="social",
        type="boolean",
        help="关闭后只使用出版社 RSS。Bluesky 和 Hacker News 本身不需要密钥。",
    ),
    SetupFieldSpec(
        key="SHENZHOU_NEWS_SOCIAL_MIN_FOLLOWERS",
        label="最低粉丝数",
        group="social",
        type="number",
        min_value=1000,
        max_value=1_000_000_000,
        step=1000,
        help="X 和 Bluesky 候选必须达到这个实时粉丝门槛，默认 10000。",
    ),
    SetupFieldSpec(
        key="SHENZHOU_NEWS_SOCIAL_MIN_ENGAGEMENT",
        label="最低互动数",
        group="social",
        type="number",
        min_value=0,
        max_value=100_000_000,
        step=1,
        help="点赞、转发或回复的合计门槛，默认 10。",
    ),
    SetupFieldSpec(
        key="SHENZHOU_NEWS_HN_MIN_SCORE",
        label="Hacker News 最低分数",
        group="social",
        type="number",
        min_value=10,
        max_value=10000,
        step=1,
        help="社区热度门槛，默认 100。Hacker News 不需要账号。",
    ),
    SetupFieldSpec(
        key="X_API_BEARER_TOKEN",
        label="X Bearer Token",
        group="x",
        type="password",
        optional=True,
        secret=True,
        docs_url="https://developer.x.com/en/portal/dashboard",
        help="可选。应用级 Recent Search，不读取你的关注列表。更推荐下面的 OAuth 用户授权。",
    ),
    SetupFieldSpec(
        key="X_OAUTH2_CLIENT_ID",
        label="X OAuth 2.0 Client ID",
        group="x",
        type="text",
        optional=True,
        docs_url="https://developer.x.com/en/portal/dashboard",
        help="在 X Developer Portal 创建应用后，打开 User authentication settings，启用 OAuth 2.0。",
    ),
    SetupFieldSpec(
        key="X_OAUTH2_CLIENT_SECRET",
        label="X OAuth 2.0 Client Secret",
        group="x",
        type="password",
        optional=True,
        secret=True,
        help="只保存在本机 .env。填好 Client ID 和 Secret 并保存后，再到晨报设置里点「连接 X」。",
    ),
    SetupFieldSpec(
        key="X_OAUTH2_REDIRECT_URI",
        label="X OAuth 回调地址",
        group="x",
        type="text",
        optional=True,
        placeholder="http://127.0.0.1:8766/api/x/oauth/callback",
        help="必须和 X Developer Portal 里填写的 Callback URI 完全一致，包括端口。",
    ),
    SetupFieldSpec(
        key="X_OAUTH2_TOKEN_PATH",
        label="本机 Token 保存路径",
        group="x",
        type="text",
        optional=True,
        placeholder="data/x/oauth_token.json",
        help="授权成功后只把用户 token 写到这个本机文件，权限应为 0600。",
    ),
    SetupFieldSpec(
        key="SHENZHOU_SCHEDULER_ENABLED",
        label="启用后端定时器",
        group="scheduler",
        type="boolean",
        help="允许到点生成晨报。浏览器出声仍需在首页先武装唤醒。",
    ),
    SetupFieldSpec(
        key="SHENZHOU_PROACTIVE_ENGINE_ENABLED",
        label="启用主动晨报引擎",
        group="scheduler",
        type="boolean",
        help="关闭后仍可手动点「生成今晨简报」。",
    ),
)

SETUP_FIELD_BY_KEY = {field.key: field for field in SETUP_FIELDS}
SECRET_KEYS = {field.key for field in SETUP_FIELDS if field.secret}
ALLOWED_SETUP_KEYS = {field.key for field in SETUP_FIELDS}

X_SETUP_GUIDE = {
    "optional": True,
    "title": "X（原推特）资讯来源是可选的",
    "benefits": [
        "读取你自己关注的账号时间线，而不是公共搜索噪音。",
        "旅游、商业等实时热点更稳；没有 X 时这些领域会降级到 Bluesky 和大媒体 RSS。",
        "只申请 tweet.read / users.read / follows.read，不会发帖。",
        "每条入选内容仍必须有外部原文链接，并且账号粉丝数达到门槛。",
    ],
    "without_it": "不配置 X 时，晨报继续使用出版社 RSS、Bluesky 和 Hacker News。",
    "steps": [
        "打开 X Developer Portal，创建 Project 和 App：https://developer.x.com/en/portal/dashboard",
        "在 User authentication settings 中启用 OAuth 2.0，App type 选 Web App，权限选 Read。",
        "Callback URI / Redirect URL 填本页的「X OAuth 回调地址」，本地默认是 http://127.0.0.1:8766/api/x/oauth/callback。",
        "把 Client ID 和 Client Secret 填进本页并保存。密钥只写本机 .env，不会出现在网页明文回显里。",
        "保存成功后，到下方 Morning Brief 的「起床设置」里点击「连接 X」，在弹出窗口完成只读授权。",
    ],
    "where": "配置入口就在本页「API 配置」的 X 分组；授权入口在 Morning Brief 的起床设置卡片。",
}


def default_env_values() -> dict[str, str]:
    return {
        "NEURALPAL_BACKEND_PORT": "8766",
        "SHENZHOU_ENV": "local",
        "SHENZHOU_TIMEZONE": "America/New_York",
        "NEURALPAL_LLM_PROVIDER": "doubao",
        "DOUBAO_API_KEY": "",
        "DOUBAO_BASE_URL": "https://ark.cn-beijing.volces.com/api/v3",
        "DOUBAO_MODEL_PRO": "doubao-seed-2-0-pro-260215",
        "DOUBAO_MODEL_LITE": "doubao-seed-2-0-lite-260215",
        "OPENAI_API_KEY": "",
        "OPENAI_REALTIME_MODEL": "gpt-realtime-2.1",
        "OPENAI_REALTIME_VOICE": "marin",
        "OPENAI_REALTIME_SPEED": "1.0",
        "OPENAI_REALTIME_RENEW_AFTER_SECONDS": "3300",
        "SHENZHOU_NEWS_SOCIAL_ENABLED": "true",
        "SHENZHOU_NEWS_SOCIAL_MIN_FOLLOWERS": "10000",
        "SHENZHOU_NEWS_SOCIAL_MIN_ENGAGEMENT": "10",
        "SHENZHOU_NEWS_HN_MIN_SCORE": "100",
        "X_API_BEARER_TOKEN": "",
        "X_OAUTH2_CLIENT_ID": "",
        "X_OAUTH2_CLIENT_SECRET": "",
        "X_OAUTH2_REDIRECT_URI": "http://127.0.0.1:8766/api/x/oauth/callback",
        "X_OAUTH2_TOKEN_PATH": "data/x/oauth_token.json",
        "SHENZHOU_SCHEDULER_ENABLED": "true",
        "SHENZHOU_PROACTIVE_ENGINE_ENABLED": "true",
    }


def mask_secret(value: str) -> str:
    token = str(value or "").strip()
    if not token:
        return ""
    if len(token) <= 4:
        return "••••"
    return f"••••{token[-4:]}"


def public_field_state(spec: SetupFieldSpec, raw: str) -> dict[str, Any]:
    configured = bool(str(raw or "").strip())
    if spec.type == "boolean":
        display = "true" if str(raw or "").strip().lower() in {"1", "true", "yes", "on"} else "false"
        return {
            **spec.model_dump(),
            "value": display,
            "configured": True,
            "masked": False,
        }
    if spec.secret:
        return {
            **spec.model_dump(),
            "value": mask_secret(raw) if configured else "",
            "configured": configured,
            "masked": configured,
        }
    return {
        **spec.model_dump(),
        "value": str(raw or ""),
        "configured": configured if spec.type in {"password", "text"} else True,
        "masked": False,
    }
