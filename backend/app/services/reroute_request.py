"""改航申请领域服务：待发船先申请改航位置，受理后才签发回执。

- 申请（等候中）只登记意向，不改写航次的原排期；
- 受理改航时在同一把锁内检查位置，同一位置只签发一张有效回执；
- 出示回执让申请进入「已回执」；
- 撤回时必须同时撤销本申请的有效回执，只释放它实际占用的那个位置。
"""
from __future__ import annotations

from typing import Any

from app.services import reroute
from app.services.base import BaseModuleService
from app.store import store

DONE_STATUSES = ("已回执", "已撤回")


class RerouteRequestService(BaseModuleService):
    MODULE = reroute.REQUEST_MODULE
    ENTITY = "改航申请"
    OPERATION_TERM = "申请改航"
    LIST_FIELDS = ["申请编号", "船舶", "原航线", "原排期", "备用航线", "可办时段", "申请说明", "登记编号", "负责人", "生效版本", "备注说明"]
    REQUIRED_FIELDS = ["申请编号", "船舶"]
    STATUS_ORDER = ["草稿", "待确认", "等候中", "已回执", "已撤回"]
    ACTION_RULES = {
        "提交申请": "待确认",
        "申请改航": "等候中",
        "受理改航": "等候中",
        "出示回执": "已回执",
        "撤回申请": "已撤回",
    }
    NEGATIVE_ACTIONS = []

    REF_FIELDS = ["voyage_id", "position_id", "original_route_id", "route_id", "receipt_id"]

    # ── 读操作 ──

    def get_receipt(self, request_id: int) -> dict[str, Any] | None:
        """本申请最近一次签发的回执（撤回后仍可查到原排期）。"""
        request = store.find(self.MODULE, request_id)
        if not request:
            return None
        if request.get("receipt_id"):
            return store.find(reroute.RECEIPT_MODULE, int(request["receipt_id"]))
        # 兼容没有回写 receipt_id 的老数据：只认本申请签发的回执
        own = [
            r for r in store.rows(reroute.RECEIPT_MODULE)
            if int(r.get("request_id") or 0) == request_id
        ]
        for receipt in own:
            if receipt.get("status") == "有效":
                return receipt
        return own[-1] if own else None

    def get_position(self, request_id: int) -> dict[str, Any] | None:
        request = store.find(self.MODULE, request_id)
        if request and request.get("position_id"):
            return store.find(reroute.POSITION_MODULE, int(request["position_id"]))
        return None

    # ── 写操作 ──

    def create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        entry, missing = super().create_entry(values)
        if entry is None:
            return None, missing
        voyage_id = entry.get("voyage_id")
        voyage = store.find("voyage", int(voyage_id)) if voyage_id not in (None, "") else None
        if voyage:
            entry["船舶"] = entry.get("船舶") or self._vessel_name(voyage.get("vessel_id"))
            entry["原排期"] = entry.get("原排期") or voyage.get("航次编号")
            entry["original_route_id"] = entry.get("original_route_id") or voyage.get("route_id")
            entry["original_voyage_id"] = voyage.get("id")
        if entry.get("original_route_id") not in (None, ""):
            entry["原航线"] = entry.get("原航线") or reroute.route_label(entry["original_route_id"])
        position_id = entry.get("position_id")
        if position_id not in (None, ""):
            position = store.find(reroute.POSITION_MODULE, int(position_id))
            if position:
                entry["备用航线"] = entry.get("备用航线") or position.get("备用航线")
                entry["可办时段"] = entry.get("可办时段") or position.get("可办时段")
        entry["备用航线"] = entry.get("备用航线") or "待分配"
        entry["可办时段"] = entry.get("可办时段") or "待定"
        if not str(entry.get("原航线") or "").strip():
            entry["原航线"] = "—"
        # 登记即进入等候，原排期保持不动
        entry["status"] = "等候中"
        entry["pending"] = True
        entry["等候原因"] = reroute.waiting_reason(entry)
        return entry, []

    def run_action(self, entry_id: int, action: str) -> tuple[dict[str, Any] | None, str]:
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
        if action not in self.ACTION_RULES:
            return None, f"动作「{action}」不属于{self.MODULE}可执行范围"
        with reroute.LOCK:
            if action in ("提交申请", "申请改航"):
                if entry.get("status") in DONE_STATUSES:
                    return None, f"改航申请 {entry.get('申请编号')} 已结束，不能再提交"
                entry["status"] = "等候中" if action == "申请改航" else "待确认"
                entry["pending"] = True
                entry["等候原因"] = reroute.waiting_reason(entry)
                return entry, f"{self.ENTITY}已{action}"
            if action == "受理改航":
                return self._accept(entry)
            if action == "出示回执":
                receipt = self._active_receipt(entry)
                if receipt is None:
                    return None, f"改航申请 {entry.get('申请编号')} 还没有有效回执，不能出示"
                entry["status"] = "已回执"
                entry["pending"] = False
                entry["receipt_id"] = receipt.get("id")
                return entry, f"已出示改航回执 {receipt.get('回执编号')}"
            if action == "撤回申请":
                return self._withdraw(entry)
        return None, f"动作「{action}」不属于{self.MODULE}可执行范围"

    # ── 内部实现 ──

    @staticmethod
    def _vessel_name(vessel_id: Any) -> str:
        vessel = store.find("vessel", int(vessel_id)) if vessel_id not in (None, "") else None
        return str(vessel.get("船名")) if vessel else "—"

    @staticmethod
    def _active_receipt(entry: dict[str, Any]) -> dict[str, Any] | None:
        """只认本申请签发的有效回执，避免误撤同一航次上其他申请的回执。"""
        receipt_id = entry.get("receipt_id")
        if receipt_id not in (None, ""):
            receipt = store.find(reroute.RECEIPT_MODULE, int(receipt_id))
            if receipt and receipt.get("status") == "有效":
                return receipt
        for receipt in store.rows(reroute.RECEIPT_MODULE):
            if (
                receipt.get("status") == "有效"
                and int(receipt.get("request_id") or 0) == int(entry.get("id") or 0)
            ):
                return receipt
        return None

    def _accept(self, entry: dict[str, Any]) -> tuple[dict[str, Any] | None, str]:
        """受理改航：核位置后签发唯一有效回执。

        原线即使已经恢复，申请方仍可主动选择改走备用线；关键是谁先受理、谁拿到
        那唯一一张有效回执，另一艘船只能按自己的原排期或继续等候。
        """
        if entry.get("status") in DONE_STATUSES:
            return None, f"改航申请 {entry.get('申请编号')} 已结束，不能再受理"
        if not str(entry.get("申请编号") or "").strip() or not str(entry.get("船舶") or "").strip():
            return None, "改航申请缺少申请编号或船舶，不能受理"
        existing = self._active_receipt(entry)
        if existing is not None:
            return entry, f"改航申请 {entry.get('申请编号')} 已有有效回执 {existing.get('回执编号')}，无需重复受理"
        position = reroute.pick_free_position(entry)
        if position is None:
            entry["status"] = "等候中"
            entry["pending"] = True
            entry["等候原因"] = reroute.waiting_reason(entry)
            return None, f"备用线没有可预约的改航位置，改航申请 {entry.get('申请编号')} 继续等候"
        if not reroute.position_is_free(position):
            entry["position_id"] = position.get("id")
            entry["status"] = "等候中"
            entry["pending"] = True
            entry["等候原因"] = reroute.waiting_reason(entry)
            return None, f"改航位置 {reroute.position_code(position)} 已有有效回执，改航申请继续等候"
        entry["position_id"] = position.get("id")
        entry["original_voyage_id"] = entry.get("voyage_id")
        receipt = reroute.issue_receipt(entry, position)
        entry["status"] = "已回执"
        entry["pending"] = False
        entry["回执编号"] = receipt.get("回执编号")
        entry["可办时段"] = receipt.get("可办时段")
        entry["备用航线"] = receipt.get("备用航线")
        entry["确认出发时刻"] = receipt.get("确认出发时刻")
        entry["等候原因"] = ""
        reroute.refresh_waiting_reasons(entry.get("original_route_id"))
        return entry, (
            f"改航申请 {entry.get('申请编号')} 已受理，签发回执 {receipt.get('回执编号')}，"
            f"占用改航位置 {reroute.position_code(position)}，确认出发时刻 {receipt.get('确认出发时刻')}"
        )

    def _withdraw(self, entry: dict[str, Any]) -> tuple[dict[str, Any] | None, str]:
        """撤回申请：作废它自己的有效回执，并且只释放它实际占用的位置。"""
        receipt = self._active_receipt(entry)
        released_code = ""
        if receipt is not None:
            receipt["status"] = "已作废"
            receipt["作废时间"] = reroute.now_text()
            receipt["pending"] = False
            position_id = receipt.get("position_id")
            original_voyage = receipt.get("original_voyage_id") or receipt.get("voyage_id")
            original_voyage_row = (
                store.find("voyage", int(original_voyage)) if original_voyage not in (None, "") else None
            )
            receipt["原排期"] = (
                receipt.get("原排期")
                or (original_voyage_row.get("航次编号") if original_voyage_row else "—")
            )
            if reroute.release_position(position_id):
                released_code = reroute.position_code(store.find(reroute.POSITION_MODULE, int(position_id)))
        entry["status"] = "已撤回"
        entry["pending"] = True
        entry["等候原因"] = ""
        entry["作废回执编号"] = receipt.get("回执编号") if receipt else ""
        reroute.refresh_waiting_reasons(entry.get("original_route_id"))
        if receipt is not None:
            return entry, (
                f"改航申请 {entry.get('申请编号')} 已撤回，回执 {receipt.get('回执编号')} 已作废"
                + (f"，释放改航位置 {released_code}" if released_code else "，未额外占用改航位置")
            )
        return entry, f"改航申请 {entry.get('申请编号')} 已撤回，此前没有占用改航位置"
