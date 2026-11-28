"""改航候选与改航预约回执测试：备用线只剩 1 个位置时的争用与释放。

验证顺序：
1. 两艘待发船同时申请同一个改航位置；
2. 先受理的一方拿到唯一回执，另一方继续等候且不改写原排期；
3. 原线恢复后，已签发的回执仍锁定备用线和可确认时刻；
4. 撤回其中一份申请，只释放它实际占用的位置，回执可查到原排期；
5. 等候方补位成功后，两条船各自落到正确的航线和发船时刻。
"""
from __future__ import annotations

from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def _create(module: str, fields: dict) -> int:
    resp = client.post(f"/api/{module}", json={"values": fields})
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["ok"], data.get("message")
    return data["entry"]["id"]


def _get(module: str, entry_id: int) -> dict:
    resp = client.get(f"/api/{module}/{entry_id}")
    assert resp.status_code == 200, resp.text
    return resp.json()


def _action(module: str, entry_id: int, action: str) -> dict:
    resp = client.post(f"/api/{module}/{entry_id}/actions", json={"action": action})
    assert resp.status_code == 200, resp.text
    return resp.json()


def _candidates(route_id: int) -> dict:
    resp = client.get(f"/api/pipeline/route/{route_id}/reroute-candidates")
    assert resp.status_code == 200, resp.text
    return resp.json()


def _state(voyage_id: int) -> dict:
    resp = client.get(f"/api/pipeline/voyage/{voyage_id}/reroute-state")
    assert resp.status_code == 200, resp.text
    return resp.json()


def _fixture(branch: str, *, pin_b: bool = True) -> dict:
    """造一条临时停航的原线 + 只有 1 个位置的备用线 + 两艘待发船。"""
    original_route_id = _create("route", {
        "起点港": f"{branch}重庆朝天门", "终点港": f"{branch}武汉阳逻港", "航程公里": "1270公里",
    })
    _action("route", original_route_id, "核定航线")
    _action("route", original_route_id, "临时停航")
    spare_route_id = _create("route", {
        "起点港": f"{branch}重庆涪陵", "终点港": f"{branch}武汉汉南", "航程公里": "1180公里",
    })
    _action("route", spare_route_id, "核定航线")

    position_id = _create("reroute_position", {
        "位置编号": f"RTP-{branch}", "原航线": "测试原线", "备用航线": "测试备用线",
        "可办时段": "2026-11-29 08:00-12:00", "可确认出发时刻": "2026-11-29 08:00",
        "route_id": spare_route_id, "original_route_id": original_route_id,
    })
    vessel_a = _create("vessel", {"船名": f"{branch}待发甲", "船舶类型": "集装箱船", "载重吨位": "3500吨"})
    vessel_b = _create("vessel", {"船名": f"{branch}待发乙", "船舶类型": "油船", "载重吨位": "8000吨"})
    voyage_a = _create("voyage", {
        "航次编号": f"{branch}-VOY-A", "计划开航": "2026-11-29 06:00", "预计到达": "2026-12-02 18:00",
        "vessel_id": vessel_a, "route_id": original_route_id,
    })
    voyage_b = _create("voyage", {
        "航次编号": f"{branch}-VOY-B", "计划开航": "2026-11-29 06:30", "预计到达": "2026-12-02 20:00",
        "vessel_id": vessel_b, "route_id": original_route_id,
    })
    request_a = _create("reroute_request", {
        "申请编号": f"{branch}-RTR-A", "船舶": f"{branch}待发甲",
        "voyage_id": voyage_a, "position_id": position_id,
    })
    request_b_fields = {
        "申请编号": f"{branch}-RTR-B", "船舶": f"{branch}待发乙", "voyage_id": voyage_b,
    }
    if pin_b:
        request_b_fields["position_id"] = position_id
    request_b = _create("reroute_request", request_b_fields)
    return {
        "original_route_id": original_route_id,
        "spare_route_id": spare_route_id,
        "position_id": position_id,
        "voyage_a": voyage_a,
        "voyage_b": voyage_b,
        "request_a": request_a,
        "request_b": request_b,
    }


def test_only_one_valid_receipt_per_position_and_waiting_keeps_schedule():
    fx = _fixture("唯一回执")

    before_a = _get("voyage", fx["voyage_a"])
    before_b = _get("voyage", fx["voyage_b"])

    result_a = _action("reroute_request", fx["request_a"], "受理改航")
    assert result_a["ok"], result_a["message"]
    receipt_a = result_a["entry"]["回执编号"]
    assert result_a["entry"]["确认出发时刻"] == "2026-11-29 08:00"

    result_b = _action("reroute_request", fx["request_b"], "受理改航")
    assert not result_b["ok"]
    assert "继续等候" in result_b["message"]
    request_b = _get("reroute_request", fx["request_b"])
    assert request_b["status"] == "等候中"
    assert "RTP-唯一回执" in request_b["等候原因"]

    # 等候中的申请没有改写原排期
    after_a = _get("voyage", fx["voyage_a"])
    after_b = _get("voyage", fx["voyage_b"])
    assert after_a["计划开航"] == before_a["计划开航"]
    assert after_b["计划开航"] == before_b["计划开航"]
    assert "可确认出发时刻" not in after_b or not after_b["可确认出发时刻"]

    # 同一位置只发出一张有效回执
    receipt_rows = client.get("/api/reroute_receipt").json()["items"]
    valid = [r for r in receipt_rows if r["status"] == "有效" and r["position_id"] == fx["position_id"]]
    assert len(valid) == 1
    assert valid[0]["回执编号"] == receipt_a

    candidates = _candidates(fx["original_route_id"])
    assert candidates["free_position_count"] == 0
    assert candidates["waiting_ships"][0]["船舶"] == "唯一回执待发乙"
    assert candidates["candidates"][0]["剩余位置"] == 0


def test_restore_withdraw_and_reassign_positions():
    fx = _fixture("恢复改航")

    _action("reroute_request", fx["request_a"], "受理改航")
    _action("reroute_request", fx["request_b"], "受理改航")  # 位置已被占，继续等候

    # 原线恢复：已签发的回执不自动改写，等候方仍不能借道
    restore = _action("route", fx["original_route_id"], "恢复通行")
    assert restore["ok"]
    state_a = _state(fx["voyage_a"])
    assert state_a["navigation_status"] == "正常"
    assert state_a["active_receipt"]["回执编号"] == state_a["receipt"]["回执编号"]
    assert state_a["confirmed_departure"] == "2026-11-29 08:00"
    state_b = _state(fx["voyage_b"])
    assert state_b["active_receipt"] is None
    # 原线恢复后等候中的申请不再改写排期，可确认时刻回到原排期
    assert state_b["confirmed_departure"] == "2026-11-29 06:30"
    assert "原线已恢复" in state_b["message"]

    # 撤回 A：回执作废，只释放 A 实际占用的那一个位置
    withdraw = _action("reroute_request", fx["request_a"], "撤回申请")
    assert withdraw["ok"]
    receipt_a = client.get(f"/api/reroute_request/{fx['request_a']}/receipt").json()
    assert receipt_a["status"] == "已作废"
    assert receipt_a["原排期"] == "恢复改航-VOY-A"
    position = _get("reroute_position", fx["position_id"])
    assert position["status"] == "可预约"
    assert _candidates(fx["original_route_id"])["free_position_count"] == 1

    # 等候方 B 补位，拿到同一位置的新回执：谁先受理，临时位置就落到谁头上。
    result_b = _action("reroute_request", fx["request_b"], "受理改航")
    assert result_b["ok"], result_b["message"]
    assert result_b["entry"]["position_id"] == fx["position_id"]

    # B 拿到回执，即使原线已恢复也按回执锁定的备用线和时刻发船
    placed_b = _action("voyage", fx["voyage_b"], "排定航次")
    assert placed_b["ok"]
    voyage_b = _get("voyage", fx["voyage_b"])
    assert voyage_b["采用航线"] == "测试备用线"
    assert voyage_b["可确认出发时刻"] == "2026-11-29 08:00"
    assert voyage_b["关联回执编号"] == result_b["entry"]["回执编号"]

    # A 已撤回且原线恢复：按原排期走原线
    placed_a = _action("voyage", fx["voyage_a"], "排定航次")
    assert placed_a["ok"]
    voyage_a = _get("voyage", fx["voyage_a"])
    assert voyage_a["采用航线"] == "恢复改航重庆朝天门→恢复改航武汉阳逻港"
    assert voyage_a["可确认出发时刻"] == "2026-11-29 06:00"
    assert voyage_a["关联回执编号"] == ""

    candidates = _candidates(fx["original_route_id"])
    assert candidates["waiting_ships"] == []
    assert candidates["free_position_count"] == 0
    statuses = {row["船舶"]: row["status"] for row in candidates["issued_receipts"]}
    assert statuses["恢复改航待发甲"] == "已作废"
    assert statuses["恢复改航待发乙"] == "有效"


def test_same_position_race_two_ships_scheduled_before_restore():
    """原线仍停航时排定航次：先拿到回执的走备用线，另一艘按原排期继续等候。

    再模拟「同位置第二艘也受理成功」的争用场景：只有一张有效回执能排进备用线，
    另一艘排定后仍写等候原因，倒逼调度员先撤旧申请再补位。
    """
    fx = _fixture("争用排定")
    accepted_a = _action("reroute_request", fx["request_a"], "受理改航")
    assert accepted_a["ok"]
    rejected_b = _action("reroute_request", fx["request_b"], "受理改航")
    assert not rejected_b["ok"]

    placed_a = _action("voyage", fx["voyage_a"], "排定航次")
    assert placed_a["ok"]
    voyage_a = _get("voyage", fx["voyage_a"])
    assert voyage_a["采用航线"] == "测试备用线"
    assert voyage_a["可确认出发时刻"] == "2026-11-29 08:00"
    assert voyage_a["关联回执编号"] == accepted_a["entry"]["回执编号"]

    # B 排定：原线停航、备用线无位，结果必须写清等候原因和不可确认
    placed_b = _action("voyage", fx["voyage_b"], "排定航次")
    assert placed_b["ok"]
    voyage_b = _get("voyage", fx["voyage_b"])
    assert voyage_b["采用航线"] == "备用线待定"
    assert voyage_b["可确认出发时刻"] == "待改航位置确认后另行通知"
    assert "占用" in placed_b["message"]

    # 恢复原线后，B 可以直接按原排期走；A 的回执仍锁定备用线时刻
    _action("route", fx["original_route_id"], "恢复通行")
    _action("voyage", fx["voyage_b"], "排定航次")
    voyage_b = _get("voyage", fx["voyage_b"])
    assert voyage_b["采用航线"] == "争用排定重庆朝天门→争用排定武汉阳逻港"
    assert voyage_b["可确认出发时刻"] == "2026-11-29 06:30"

    state_a = _state(fx["voyage_a"])
    assert state_a["active_receipt"]["确认出发时刻"] == "2026-11-29 08:00"
    assert state_a["planned_line"] == "测试备用线"


def test_withdraw_only_releases_its_own_position():
    fx = _fixture("只放自占", pin_b=False)
    # 再加一个位置，撤回 A 不应把 B 占着的另一个位置也放掉
    second_position = _create("reroute_position", {
        "位置编号": "RTP-只放自占-2", "原航线": "测试原线", "备用航线": "测试备用线",
        "可办时段": "2026-11-29 13:00-17:00", "可确认出发时刻": "2026-11-29 13:00",
        "route_id": fx["spare_route_id"], "original_route_id": fx["original_route_id"],
    })
    _action("reroute_request", fx["request_a"], "受理改航")
    assigned_b = _action("reroute_request", fx["request_b"], "受理改航")
    assert assigned_b["ok"]
    assert assigned_b["entry"]["position_id"] == second_position

    _action("reroute_request", fx["request_a"], "撤回申请")
    assert _get("reroute_position", fx["position_id"])["status"] == "可预约"
    assert _get("reroute_position", second_position)["status"] == "已占用"
    assert _state(fx["voyage_b"])["active_receipt"]["船舶"] == "只放自占待发乙"


def test_candidate_view_shows_line_slot_and_receipt():
    fx = _fixture("候选视图")
    _action("reroute_request", fx["request_a"], "受理改航")

    candidates = _candidates(fx["original_route_id"])
    assert candidates["found"]
    assert candidates["原航线"] == "候选视图重庆朝天门→候选视图武汉阳逻港"
    candidate = candidates["candidates"][0]
    assert candidate["备用航线"] == "测试备用线"
    assert candidate["可办时段"] == "2026-11-29 08:00-12:00"
    assert candidate["可确认出发时刻"] == "2026-11-29 08:00"
    assert candidate["剩余位置"] == 0
    assert candidate["positions"][0]["held_by"] == "候选视图待发甲"

    assert candidates["issued_receipts"][0]["船舶"] == "候选视图待发甲"
    assert candidates["waiting_ships"][0]["船舶"] == "候选视图待发乙"
    assert "占用" in candidates["waiting_ships"][0]["等候原因"]


def test_present_and_revoke_receipt_keeps_original_schedule():
    """出示回执进入已回执；撤销回执走申请撤回，原排期仍可查到。"""
    fx = _fixture("回执动作")
    accepted = _action("reroute_request", fx["request_a"], "受理改航")
    receipt_id = accepted["entry"]["receipt_id"]

    presented = _action("reroute_request", fx["request_a"], "出示回执")
    assert presented["ok"]
    assert presented["entry"]["status"] == "已回执"

    revoked = _action("reroute_receipt", int(receipt_id), "撤销回执")
    assert revoked["ok"]
    request_a = _get("reroute_request", fx["request_a"])
    assert request_a["status"] == "已撤回"
    assert _get("reroute_receipt", int(receipt_id))["status"] == "已作废"
    assert _get("reroute_position", fx["position_id"])["status"] == "可预约"

    # 原排期字段始终没有被改写
    voyage_a = _get("voyage", fx["voyage_a"])
    assert voyage_a["计划开航"] == "2026-11-29 06:00"
    receipt = client.get(f"/api/reroute_request/{fx['request_a']}/receipt").json()
    assert receipt["原排期"] == "回执动作-VOY-A"


def test_receipt_cannot_be_created_by_hand():
    resp = client.post("/api/reroute_receipt", json={"values": {"回执编号": "FAKE-0001"}})
    data = resp.json()
    assert not data["ok"]
    assert "自动签发" in data["message"]
    items = client.get("/api/reroute_receipt").json()["items"]
    assert all(row["回执编号"] != "FAKE-0001" for row in items)
