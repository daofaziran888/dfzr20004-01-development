"""航线编排领域服务：关联水位、气象、禁限航与改航位置。"""
from __future__ import annotations

from typing import Any

from app.services import reroute
from app.services.base import BaseModuleService
from app.store import store


class RouteService(BaseModuleService):
    MODULE = "route"
    ENTITY = "航线"
    OPERATION_TERM = "核定航线"
    LIST_FIELDS = ["起点港", "终点港", "航程公里", "通航等级", "登记编号", "负责人", "生效版本", "备注说明"]
    REQUIRED_FIELDS = ["起点港", "终点港", "航程公里"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {
        "核定航线": "已确认",
        "提交确认": "待确认",
        "撤回记录": "已撤回",
        "临时停航": "已确认",
        "恢复通行": "已确认",
    }
    NEGATIVE_ACTIONS = []

    def run_action(self, entry_id: int, action: str) -> tuple[dict[str, Any] | None, str]:
        """停航 / 恢复只改通航状态，不动航线本身的核定状态。"""
        if action not in ("临时停航", "恢复通行"):
            return super().run_action(entry_id, action)
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
        with reroute.LOCK:
            if action == "临时停航":
                entry["通航状态"] = "临时停航"
                entry["停航原因"] = entry.get("停航原因") or "调度员临时停航"
                entry["abnormal"] = True
                reroute.refresh_waiting_reasons()
                return entry, f"{self.ENTITY}已临时停航"
            entry["通航状态"] = "正常"
            entry["停航原因"] = ""
            entry["abnormal"] = False
            reroute.refresh_waiting_reasons()
            return entry, f"{self.ENTITY}已恢复通行"

    def get_voyages(self, route_id: int) -> list[dict[str, Any]]:
        """获取该航线的所有航次。"""
        return [r for r in store.rows("voyage") if r.get("route_id") == route_id]

    def get_water_gauges(self, route_id: int) -> list[dict[str, Any]]:
        """获取该航线的水位监测记录。"""
        return [r for r in store.rows("water_gauge") if r.get("route_id") == route_id]

    def get_weather_alerts(self, route_id: int) -> list[dict[str, Any]]:
        """获取该航线的气象预警。"""
        return [r for r in store.rows("weather_alert") if r.get("route_id") == route_id]

    def get_season_bans(self, route_id: int) -> list[dict[str, Any]]:
        """获取该航线的禁限航令。"""
        return [r for r in store.rows("season_ban") if r.get("route_id") == route_id]

    def get_reroute_positions(self, route_id: int) -> list[dict[str, Any]]:
        """获取以该航线为原航线的改航位置。"""
        return reroute.positions_for_original_route(route_id)
