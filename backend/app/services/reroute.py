"""改航编排共享规则：位置占用、回执签发/释放、候航原因。

改航的三条硬约束集中在这里，申请、回执、航次排定和候选视图都复用：
1. 同一个改航位置同一时刻只能有一张「有效」回执；
2. 等候中的申请只登记意向，不改写原排期；
3. 撤销时只释放该申请通过回执实际占用的那一个位置。
"""
from __future__ import annotations

import re
import threading
from datetime import datetime
from typing import Any

from app.store import store

LOCK = threading.RLock()

POSITION_MODULE = "reroute_position"
REQUEST_MODULE = "reroute_request"
RECEIPT_MODULE = "reroute_receipt"

_TIME_PATTERN = re.compile(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}")


def next_id(module: str) -> int:
    rows = store.rows(module)
    return max((int(row.get("id", 0)) for row in rows), default=0) + 1


def now_text() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M")


def route_label(route_id: Any) -> str:
    route = store.find("route", int(route_id)) if route_id not in (None, "") else None
    if not route:
        return "—"
    return f"{route.get('起点港', '—')}→{route.get('终点港', '—')}"


def navigation_status(route_id: Any) -> str:
    route = store.find("route", int(route_id)) if route_id not in (None, "") else None
    return str(route.get("通航状态") or "正常") if route else "未知"


def is_line_open(route_id: Any) -> bool:
    return navigation_status(route_id) != "临时停航"


def confirm_time(position: dict[str, Any]) -> str:
    """可确认出发时刻：优先取位置上的显式时刻，否则从可办时段里取起始时间。"""
    explicit = str(position.get("可确认出发时刻") or "").strip()
    if explicit:
        return explicit
    match = _TIME_PATTERN.search(str(position.get("可办时段") or ""))
    return match.group(0) if match else "待定"


def valid_receipt_for_position(position_id: Any) -> dict[str, Any] | None:
    if position_id in (None, ""):
        return None
    wanted = int(position_id)
    for row in store.rows(RECEIPT_MODULE):
        if row.get("status") == "有效" and int(row.get("position_id") or 0) == wanted:
            return row
    return None


def position_is_free(position: dict[str, Any]) -> bool:
    """可预约且没有有效回执占着，才算真正空出来的位置。"""
    return (
        position.get("status") == "可预约"
        and valid_receipt_for_position(position.get("id")) is None
    )


def positions_for_original_route(original_route_id: Any) -> list[dict[str, Any]]:
    if original_route_id in (None, ""):
        return []
    wanted = int(original_route_id)
    return [
        row for row in store.rows(POSITION_MODULE)
        if int(row.get("original_route_id") or 0) == wanted
    ]


def free_position_count(original_route_id: Any = None) -> int:
    positions = (
        positions_for_original_route(original_route_id)
        if original_route_id not in (None, "")
        else list(store.rows(POSITION_MODULE))
    )
    return sum(1 for position in positions if position_is_free(position))


def pick_free_position(request: dict[str, Any]) -> dict[str, Any] | None:
    """优先使用申请指定的位置；未指定时按编号补一个仍可预约的位置。"""
    position_id = request.get("position_id")
    if position_id not in (None, ""):
        return store.find(POSITION_MODULE, int(position_id))
    candidates = sorted(
        positions_for_original_route(request.get("original_route_id")),
        key=lambda row: int(row.get("id", 0)),
    )
    for position in candidates:
        if position_is_free(position):
            return position
    return None


def issue_receipt(request: dict[str, Any], position: dict[str, Any]) -> dict[str, Any]:
    """为申请签发回执，并占用该位置。调用方必须持有 LOCK。"""
    receipt_id = next_id(RECEIPT_MODULE)
    voyage_id = request.get("voyage_id")
    voyage = store.find("voyage", int(voyage_id)) if voyage_id not in (None, "") else None
    original_route_id = request.get("original_route_id") or position.get("original_route_id")
    original_route = (
        store.find("route", int(original_route_id))
        if original_route_id not in (None, "")
        else None
    )
    receipt = {
        "id": receipt_id,
        "status": "有效",
        "pending": False,
        "abnormal": False,
        "回执编号": f"RERC-{receipt_id:04d}",
        "船舶": request.get("船舶"),
        "原航线": (
            f"{original_route.get('起点港', '—')}→{original_route.get('终点港', '—')}"
            if original_route else request.get("原航线", "—")
        ),
        "原排期": (
            voyage.get("航次编号") if voyage else request.get("原排期", "—")
        ),
        "备用航线": position.get("备用航线") or route_label(position.get("route_id")),
        "可办时段": position.get("可办时段", "—"),
        "确认出发时刻": confirm_time(position),
        "签发说明": f"由改航申请 {request.get('申请编号', '—')} 签发给 {request.get('船舶', '—')}",
        "签发时间": now_text(),
        "request_id": int(request["id"]),
        "position_id": int(position["id"]),
        "voyage_id": int(voyage_id) if voyage_id not in (None, "") else None,
        "original_voyage_id": int(voyage_id) if voyage_id not in (None, "") else None,
        "original_route_id": int(original_route_id) if original_route_id not in (None, "") else None,
        "route_id": int(position["route_id"]) if position.get("route_id") not in (None, "") else None,
    }
    store.rows(RECEIPT_MODULE).append(receipt)
    position["status"] = "已占用"
    request["receipt_id"] = receipt_id
    return receipt


def release_position(position_id: Any) -> bool:
    """只释放指定位置；若该位置仍有别的有效回执占用则不动。"""
    if position_id in (None, ""):
        return False
    position = store.find(POSITION_MODULE, int(position_id))
    if position is None or position.get("status") != "已占用":
        return False
    if valid_receipt_for_position(position_id) is not None:
        return False
    position["status"] = "可预约"
    return True


def position_code(position: dict[str, Any] | None) -> str:
    if not position:
        return "—"
    return str(position.get("位置编号") or f"位置{position.get('id')}")


def waiting_reason(request: dict[str, Any]) -> str:
    """给等候中的申请写清为什么当前走不了备用线。"""
    original_route_id = request.get("original_route_id")
    free = free_position_count(original_route_id)
    line_open = original_route_id in (None, "") or is_line_open(original_route_id)
    if line_open:
        # 原线恢复后，等候中的申请仍可选择备用线，但已经不再阻挡原排期
        return (
            f"原航线已恢复通行，可按原排期 {request.get('原排期', '—')} 走原线；"
            f"如需改走备用线，仍有 {free} 个位置可候补"
        )
    position = (
        store.find(POSITION_MODULE, int(request["position_id"]))
        if request.get("position_id") not in (None, "")
        else None
    )
    if request.get("position_id") in (None, ""):
        if free > 0:
            return f"尚未选定改航位置，备用线还有 {free} 个位置，等待调度员分配可办时段"
        return f"备用线没有空余改航位置（可用 {free} 个），等待其他船撤回后释放位置"
    if position is None:
        return "指定的改航位置不存在，备用线无法安排"
    if position.get("status") == "已关闭":
        return f"改航位置 {position_code(position)} 已关闭，备用线仅剩 {free} 个位置"
    holder = valid_receipt_for_position(position.get("id"))
    if holder is not None:
        return (
            f"改航位置 {position_code(position)} 已由{holder.get('船舶', '其他船舶')}"
            f"的有效回执占用，备用线仅剩 {free} 个位置"
        )
    if position.get("status") == "已占用":
        return f"改航位置 {position_code(position)} 已被占用，备用线仅剩 {free} 个位置"
    return f"改航位置 {position_code(position)} 仍可预约，等待调度员受理改航"


def refresh_waiting_reasons(original_route_id: Any = None) -> None:
    """位置占用变化后，重算所有等候中申请的受阻原因，避免展示过期说明。"""
    for row in store.rows(REQUEST_MODULE):
        if row.get("status") not in ("草稿", "待确认", "等候中"):
            continue
        if (
            original_route_id not in (None, "")
            and int(row.get("original_route_id") or 0) != int(original_route_id)
        ):
            continue
        row["等候原因"] = waiting_reason(row)
