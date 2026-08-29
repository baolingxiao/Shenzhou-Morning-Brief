"""Verified execution receipts for all user-visible side effects.

Natural language is never accepted as proof that an action happened.  The
execution layer creates these receipts and the chat layer may only describe
the state recorded here.
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from typing import Any, Iterable


SUCCESS = "SUCCESS"
PARTIAL = "PARTIAL"
PENDING = "PENDING"
FAILED = "FAILED"

SIDE_EFFECT_ACTIONS = {
    "CREATE",
    "UPDATE",
    "MOVE",
    "CANCEL",
    "DELETE",
    "REMINDER_CREATE",
    "CALENDAR_SYNC",
}


@dataclass(frozen=True)
class ExecutionReceipt:
    action: str
    result: str
    entity_id: str = ""
    local_result: str = "UNKNOWN"
    external_result: str = "UNKNOWN"
    before: dict[str, Any] = field(default_factory=dict)
    after: dict[str, Any] = field(default_factory=dict)
    error: str = ""
    details: dict[str, Any] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


def make_execution_receipt(
    action: str,
    *,
    result: str,
    entity_id: str = "",
    local_result: str = "UNKNOWN",
    external_result: str = "UNKNOWN",
    before: dict[str, Any] | None = None,
    after: dict[str, Any] | None = None,
    error: str = "",
    details: dict[str, Any] | None = None,
) -> dict[str, Any]:
    normalized_action = str(action or "").strip().upper()
    normalized_result = str(result or "").strip().upper()
    if normalized_action not in SIDE_EFFECT_ACTIONS:
        raise ValueError(f"unsupported side-effect action: {normalized_action}")
    if normalized_result not in {SUCCESS, PARTIAL, PENDING, FAILED}:
        raise ValueError(f"unsupported execution result: {normalized_result}")
    return ExecutionReceipt(
        action=normalized_action,
        result=normalized_result,
        entity_id=str(entity_id or ""),
        local_result=str(local_result or "UNKNOWN").upper(),
        external_result=str(external_result or "UNKNOWN").upper(),
        before=dict(before or {}),
        after=dict(after or {}),
        error=str(error or ""),
        details=dict(details or {}),
    ).as_dict()


def receipt_from_sync(
    action: str,
    *,
    entity_id: str,
    sync: dict[str, Any] | None,
    before: dict[str, Any] | None = None,
    after: dict[str, Any] | None = None,
) -> dict[str, Any]:
    payload = dict(sync or {})
    skipped = bool(payload.get("skipped"))
    external_ok = bool(payload.get("ok"))
    if external_ok:
        result = SUCCESS
        external_result = "NOT_APPLICABLE" if skipped else SUCCESS
    else:
        result = PENDING
        external_result = PENDING
    return make_execution_receipt(
        action,
        result=result,
        entity_id=entity_id,
        local_result=SUCCESS,
        external_result=external_result,
        before=before,
        after=after,
        error=str(payload.get("error") or ""),
        details={key: value for key, value in payload.items() if key not in {"error", "receipt"}},
    )


_RESOURCE_WORDS = (
    "提醒", "日程", "日历", "calendar", "任务", "待办", "草案", "规则", "事件", "会议", "课程", "没做完",
)
_REQUEST_WORDS = (
    "创建", "设置", "建立", "提醒", "加入", "写入", "同步", "移动", "移到", "挪到", "改到",
    "调整到", "更新", "取消", "删除", "删掉", "帮我", "remind", "move", "cancel", "delete",
)
_COMPLETION_PATTERNS = (
    r"已(?:经)?(?:成功)?(?:创建|设置|加入|写入|同步|移动|挪|更新|取消|删除|完成)",
    r"(?:创建|设置|加入|写入|同步|移动|更新|取消|删除)好了",
    r"(?:done|created|updated|moved|cancelled|canceled|deleted|synced)\b",
    r"(?:我)?(?:会|将|到时).{0,18}提醒",
    r"(?:我)?(?:已经|已|都|全)(?:先|暂时)?(?:帮你|给你)?(?:把)?.{0,28}"
    r"(?:挪到|移到|往后挪|往后放|往后排|延后(?:到)?|推迟(?:到)?|顺延|收起|归置(?:好)?|存(?:好|下|到|着)|锁死|锁定|记好|记到|记清楚)",
    r"我(?:已经|已|都|全)?(?:帮你|给你)(?:把)?.{0,28}(?:都|全|自动)?.{0,10}"
    r"(?:往后挪|挪到|移到|往后放|往后排|延后(?:到)?|推迟(?:到)?|顺延|收起|归置(?:好)?|存(?:好|下|到|着)|锁死|锁定)",
    r"我(?:先|暂时)?(?:帮你|给你)?把.{0,36}"
    r"(?:放在|放到|排在|排到|安排到|预排到|挪到|移到)",
    r"(?:其他|其它|剩下).{0,28}(?:都|全|自动).{0,12}"
    r"(?:往后挪|挪到|移到|往后放|往后排|延后(?:到)?|推迟(?:到)?|顺延|收起|归置(?:好)?|存(?:好|下|到|着))",
    r"我(?:已|都)?(?:记好|记到|记录好|记清楚)",
    r"(?:明天|到时|之后)(?:我)?(?:会|将).{0,18}(?:安排到|排到|调整到|同步到|写入)",
)
_CONFIRMATION_OFFER_PATTERNS = (
    r"(?:确认|同意|允许).{0,40}(?:执行|操作|调整|移动|挪动|修改|改|创建|删除|取消|写入|同步|日历|日程|任务)",
    r"(?:执行|操作|调整|移动|挪动|修改|改|创建|删除|取消|写入|同步|日历|日程|任务).{0,40}(?:确认|同意|允许)",
    r"要不要我.{0,24}(?:调整|移动|挪动|修改|创建|删除|取消|写入|同步)",
    r"(?:调整后|修改后|重新安排)[\s\S]{0,240}(?:你看|这样)[\s\S]{0,12}(?:可以|行|没问题)",
)


def has_side_effect_request(user_text: str) -> bool:
    normalized = str(user_text or "").casefold()
    return any(word in normalized for word in _RESOURCE_WORDS) and any(
        word in normalized for word in _REQUEST_WORDS
    )


def has_side_effect_claim(assistant_text: str) -> bool:
    """Return True when the assistant claims a state-changing resource changed."""
    normalized = str(assistant_text or "").casefold()
    return any(word in normalized for word in _RESOURCE_WORDS)


def contains_completion_language(text: str) -> bool:
    return any(re.search(pattern, str(text or ""), re.IGNORECASE) for pattern in _COMPLETION_PATTERNS)


def asks_for_execution_confirmation(text: str) -> bool:
    """Detect an offer whose follow-up confirmation could mutate state."""
    return any(
        re.search(pattern, str(text or ""), re.IGNORECASE)
        for pattern in _CONFIRMATION_OFFER_PATTERNS
    )


def enforce_execution_truth(
    *,
    user_text: str,
    assistant_text: str,
    receipts: Iterable[dict[str, Any]] | None,
) -> str:
    """Block completion language unless a verified receipt supports it."""
    rows = [dict(row) for row in (receipts or []) if isinstance(row, dict)]
    side_effect_context = has_side_effect_request(user_text) or has_side_effect_claim(assistant_text)
    if not side_effect_context or not contains_completion_language(assistant_text):
        return assistant_text
    if not rows:
        return "我没有收到执行层的成功回执。当前没有验证到实际变更。"

    results = {str(row.get("result") or "").upper() for row in rows}
    if results <= {FAILED}:
        error = next((str(row.get("error") or "").strip() for row in rows if row.get("error")), "执行层未返回成功结果")
        return f"我尝试执行，但没有成功：{error}。"
    if PENDING in results or PARTIAL in results:
        return "修改已保存在本地，但 Google Calendar 还没有确认同步。"
    return assistant_text
