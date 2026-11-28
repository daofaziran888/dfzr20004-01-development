"""改航预约回执领域服务：回执是改航位置的占用凭证。

回执只读：签发由改航申请受理完成，作废由撤回申请完成。
「撤销回执」等价于撤回签发它的申请，保证位置释放和申请状态一起变化。
"""
from __future__ import annotations

from typing import Any

from app.services import reroute
from app.services.base import BaseModuleService
from app.store import store


class RerouteReceiptService(BaseModuleService):
    MODULE = reroute.RECEIPT_MODULE
    ENTITY = "改航回执"
    OPERATION_TERM = "签发回执"
    LIST_FIELDS = ["回执编号", "船舶", "原航线", "原排期", "备用航线", "可办时段", "确认出发时刻", "签发说明"]
    REQUIRED_FIELDS = ["回执编号"]
    STATUS_ORDER = ["有效", "已作废", "已释放"]
    ACTION_RULES = {"撤销回执": "已作废"}
    NEGATIVE_ACTIONS = []

    REF_FIELDS = ["request_id", "position_id", "voyage_id", "original_voyage_id", "original_route_id", "route_id"]

    # 回执只能由受理改航申请签发，单独登记会凭空占用位置
    CREATE_ERROR = "改航回执由改航申请受理后自动签发，不能手工登记"

    def run_action(self, entry_id: int, action: str) -> tuple[dict[str, Any] | None, str]:
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
        if action != "撤销回执":
            return None, f"动作「{action}」不属于{self.MODULE}可执行范围"
        with reroute.LOCK:
            if entry.get("status") != "有效":
                return None, f"回执 {entry.get('回执编号')} 不是有效状态，无需撤销"
            request_id = entry.get("request_id")
            request = store.find(reroute.REQUEST_MODULE, int(request_id)) if request_id not in (None, "") else None
            if request is not None:
                # 走申请撤回：同一笔申请、同一个位置、同一张回执一起收口
                request_service().run_action(int(request["id"]), "撤回申请")
            if entry.get("status") == "有效":
                entry["status"] = "已作废"
                entry["作废时间"] = reroute.now_text()
                reroute.release_position(entry.get("position_id"))
            return entry, f"回执 {entry.get('回执编号')} 已撤销，原排期 {entry.get('原排期', '—')} 仍可查询"

    def get_request(self, receipt_id: int) -> dict[str, Any] | None:
        entry = store.find(self.MODULE, receipt_id)
        if entry and entry.get("request_id"):
            return store.find(reroute.REQUEST_MODULE, int(entry["request_id"]))
        return None


def request_service() -> BaseModuleService:
    # 延迟导入，避免申请服务和回执服务在模块加载时互相引用
    from app.services.reroute_request import RerouteRequestService

    return RerouteRequestService()
