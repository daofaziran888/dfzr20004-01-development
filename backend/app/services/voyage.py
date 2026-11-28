"""航次计划领域服务：关联船舶、航线，是跨模块数据流的核心枢纽。"""
from __future__ import annotations

from typing import Any

from app.services import reroute
from app.services.base import BaseModuleService
from app.store import store


class VoyageService(BaseModuleService):
    MODULE = "voyage"
    ENTITY = "航次"
    OPERATION_TERM = "排定航次"
    LIST_FIELDS = ["航次编号", "计划开航", "预计到达", "承运货类", "登记编号", "负责人", "生效版本", "备注说明"]
    REQUIRED_FIELDS = ["航次编号", "计划开航", "预计到达"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"排定航次": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = []

    REF_FIELDS = ["vessel_id", "route_id"]

    def get_lock_bookings(self, voyage_id: int) -> list[dict[str, Any]]:
        """获取该航次的过闸排班。"""
        return [r for r in store.rows("lock_booking") if r.get("voyage_id") == voyage_id]

    def get_cargo_manifests(self, voyage_id: int) -> list[dict[str, Any]]:
        """获取该航次的货物运单。"""
        return [r for r in store.rows("cargo_manifest") if r.get("voyage_id") == voyage_id]

    def get_load_plans(self, voyage_id: int) -> list[dict[str, Any]]:
        """获取该航次的配载方案。"""
        return [r for r in store.rows("load_plan") if r.get("voyage_id") == voyage_id]

    def get_fuel_supplies(self, voyage_id: int) -> list[dict[str, Any]]:
        """获取该航次的燃油补给。"""
        return [r for r in store.rows("fuel_supply") if r.get("voyage_id") == voyage_id]

    def get_port_berths(self, voyage_id: int) -> list[dict[str, Any]]:
        """获取该航次的港口泊位。"""
        return [r for r in store.rows("port_berth") if r.get("voyage_id") == voyage_id]

    def get_discharges(self, voyage_id: int) -> list[dict[str, Any]]:
        """获取该航次的卸货记录。"""
        return [r for r in store.rows("discharge") if r.get("voyage_id") == voyage_id]

    def get_incident_logs(self, voyage_id: int) -> list[dict[str, Any]]:
        """获取该航次的航行事件。"""
        return [r for r in store.rows("incident_log") if r.get("voyage_id") == voyage_id]

    def get_ais_tracks(self, voyage_id: int) -> list[dict[str, Any]]:
        """获取该航次的航迹。"""
        return [r for r in store.rows("ais_track") if r.get("voyage_id") == voyage_id]

    def get_toll_fees(self, voyage_id: int) -> list[dict[str, Any]]:
        """获取该航次的规费。"""
        return [r for r in store.rows("toll_fee") if r.get("voyage_id") == voyage_id]

    def get_cargo_damages(self, voyage_id: int) -> list[dict[str, Any]]:
        """获取该航次的货损记录。"""
        return [r for r in store.rows("cargo_damage") if r.get("voyage_id") == voyage_id]

    # ── 改航联动 ──

    def get_reroute_receipt(self, voyage_id: int) -> dict[str, Any] | None:
        """当前有效的改航预约回执；没有则返回最近一张作废回执供追溯。"""
        voyage = store.find(self.MODULE, voyage_id)
        if voyage is None:
            return None
        receipts = [
            r for r in store.rows(reroute.RECEIPT_MODULE)
            if int(r.get("voyage_id") or 0) == voyage_id
        ]
        for receipt in receipts:
            if receipt.get("status") == "有效":
                return receipt
        return receipts[-1] if receipts else None

    def reroute_state(self, voyage_id: int) -> dict[str, Any]:
        """排定航次时要写清的结果：走哪条线、哪个时刻、为什么还在等。"""
        voyage = store.find(self.MODULE, voyage_id)
        if voyage is None:
            return {"found": False, "voyage_id": voyage_id}
        original_route_id = voyage.get("route_id")
        original_route = (
            store.find("route", int(original_route_id)) if original_route_id not in (None, "") else None
        )
        receipt = self.get_reroute_receipt(voyage_id)
        active_receipt = receipt if receipt and receipt.get("status") == "有效" else None
        requests = [
            r for r in store.rows(reroute.REQUEST_MODULE)
            if int(r.get("voyage_id") or 0) == voyage_id
        ]
        waiting = [r for r in requests if r.get("status") in ("草稿", "待确认", "等候中")]
        blocked_reason = ""
        line_open = reroute.is_line_open(original_route_id)
        if not line_open:
            blocked_reason = (
                f"原航线 {reroute.route_label(original_route_id)} 临时停航"
            )
        if waiting and not line_open:
            blocked_reason = waiting[0].get("等候原因") or blocked_reason
        if active_receipt is not None:
            # 回执一旦生效就锁定了备用线和可确认时刻，原线恢复也不会自动改写
            depart_at = active_receipt.get("确认出发时刻", "待定")
            line = active_receipt.get("备用航线", "—")
            message = f"走备用线 {line}，可确认出发时刻 {depart_at}"
            blocked_reason = ""
        elif line_open:
            # 原线已恢复：等候中的改航申请不再阻挡本航次，按原排期走原线
            depart_at = str(voyage.get("计划开航") or "待定")
            line = reroute.route_label(original_route_id)
            message = f"原线已恢复，按原排期 {depart_at} 走 {line}"
        elif waiting:
            depart_at = "待改航位置确认后另行通知"
            line = "备用线待定"
            message = (
                f"暂无可用备用线，{blocked_reason or '改航申请等候中'}，"
                f"原排期 {voyage.get('计划开航', '—')} 不改"
            )
        else:
            depart_at = "待原线恢复或改航位置确认"
            line = "原线停航，备用线待定"
            message = f"{blocked_reason}，原排期 {voyage.get('计划开航', '—')} 保留，暂不可确认出发"
        return {
            "found": True,
            "voyage_id": voyage_id,
            "voyage_no": voyage.get("航次编号"),
            "original_route": reroute.route_label(original_route_id),
            "original_departure": voyage.get("计划开航"),
            "navigation_status": reroute.navigation_status(original_route_id),
            "confirmed_departure": depart_at,
            "planned_line": line,
            "message": message,
            "blocked_reason": blocked_reason,
            "receipt": receipt,
            "active_receipt": active_receipt,
            "waiting_requests": [
                {
                    "id": r.get("id"),
                    "申请编号": r.get("申请编号"),
                    "船舶": r.get("船舶"),
                    "状态": r.get("status"),
                    "等候原因": r.get("等候原因") or reroute.waiting_reason(r),
                }
                for r in waiting
            ],
            "original_route_meta": original_route,
        }

    def run_action(self, entry_id: int, action: str) -> tuple[dict[str, Any] | None, str]:
        entry, message = super().run_action(entry_id, action)
        if entry is None or action != "排定航次":
            return entry, message
        # 排定航次的结果必须写清可确认的出发时刻，以及仍在等候的船
        state = self.reroute_state(entry_id)
        entry["排定结果"] = state.get("message")
        entry["可确认出发时刻"] = state.get("confirmed_departure")
        entry["采用航线"] = state.get("planned_line")
        entry["关联回执编号"] = (
            state["active_receipt"].get("回执编号") if state.get("active_receipt") else ""
        )
        return entry, state.get("message") or message
