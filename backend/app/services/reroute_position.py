"""改航位置领域服务：一条备用线本次开放的位置与可办时段。

位置是容纳一艘待发船的最小单位：一个位置同一时刻只承接一张有效回执。
关闭位置时只改「可预约/已占用/已关闭」，已发出的回执保留供查询。
"""
from __future__ import annotations

from typing import Any

from app.services import reroute
from app.services.base import BaseModuleService
from app.store import store


class ReroutePositionService(BaseModuleService):
    MODULE = reroute.POSITION_MODULE
    ENTITY = "改航位置"
    OPERATION_TERM = "启用位置"
    LIST_FIELDS = ["位置编号", "原航线", "备用航线", "可办时段", "容量说明", "登记编号", "负责人", "生效版本", "备注说明"]
    REQUIRED_FIELDS = ["位置编号", "原航线", "备用航线"]
    STATUS_ORDER = ["可预约", "已占用", "已关闭", "已撤回"]
    ACTION_RULES = {
        "启用位置": "可预约",
        "占用位置": "已占用",
        "关闭位置": "已关闭",
        "撤回记录": "已撤回",
    }
    NEGATIVE_ACTIONS = []

    REF_FIELDS = ["route_id", "original_route_id"]

    def create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        entry, missing = super().create_entry(values)
        if entry is None:
            return None, missing
        entry["可办时段"] = values.get("可办时段") or entry.get("可办时段") or ""
        entry["容量说明"] = values.get("容量说明") or entry.get("容量说明") or "1艘/位置"
        # 新登记的位置直接可预约，否则受理改航时永远挑不到它
        entry["可确认出发时刻"] = values.get("可确认出发时刻") or reroute.confirm_time(entry)
        return entry, []

    def run_action(self, entry_id: int, action: str) -> tuple[dict[str, Any] | None, str]:
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
        if action not in self.ACTION_RULES:
            return None, f"动作「{action}」不属于{self.MODULE}可执行范围"
        with reroute.LOCK:
            if action == "占用位置":
                if reroute.valid_receipt_for_position(entry_id) is not None:
                    return None, f"改航位置 {reroute.position_code(entry)} 已有有效回执，不能重复占用"
                entry["status"] = "已占用"
                return entry, f"{self.ENTITY}已占用"
            if action == "启用位置":
                if reroute.valid_receipt_for_position(entry_id) is not None:
                    return None, f"改航位置 {reroute.position_code(entry)} 仍被有效回执占用，不能重新启用"
                entry["status"] = "可预约"
                return entry, f"{self.ENTITY}已启用"
            if action == "关闭位置":
                entry["status"] = "已关闭"
                return entry, f"{self.ENTITY}已关闭，已发出的回执仍可查询"
            if action == "撤回记录":
                entry["status"] = "已撤回"
                entry["pending"] = True
                return entry, f"{self.ENTITY}已撤回"
        return super().run_action(entry_id, action)
