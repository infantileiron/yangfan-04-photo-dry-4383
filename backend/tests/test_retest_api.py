"""End-to-end booking flow against a throwaway SQLite database.

SQLite cannot enforce MySQL row locks, so the collision case runs sequentially:
the second order confirms after the first and must re-plan against the slots
that remain. On MySQL the same path is serialized by SELECT ... FOR UPDATE.
"""

import uuid

import pytest
from fastapi.testclient import TestClient

from scripts.seed_demo import DEMO_SLOT_DATE, PASSWORD, seed
from src.main import app
from src.services.executor import claim, execute

DAY = DEMO_SLOT_DATE.isoformat()


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as test_client:
        seed()
        yield test_client


@pytest.fixture(scope="module")
def ready(client):
    token = client.post("/api/auth/login", json={"email": "analyst@demo.local", "password": PASSWORD}).json()["token"]
    auth = {"Authorization": "Bearer " + token}
    dataset_id = client.get("/api/datasets", headers=auth).json()[0]["id"]
    run_id = client.post("/api/runs", headers=auth, json={
        "dataset_id": dataset_id, "label": "返测测试", "parameter": 90,
    }).json()["id"]
    while True:
        job = claim()
        if job is None:
            break
        execute(job)
    return client, auth, run_id


def plan_defaults(ready, run_id):
    client, auth, _ = ready
    response = client.post("/api/retest/plan", headers=auth, json={
        "run_id": run_id, "slot_date": DAY, "strips": None,
    })
    assert response.status_code == 200, response.text
    return response.json()


def test_board_and_plan(ready):
    client, auth, run_id = ready
    board = client.get(f"/api/retest/booths?date={DAY}", headers=auth).json()
    assert len(board["booths"]) == 18
    assert len(board["slots"]) == 72
    assert 0 < sum(slot["is_open"] for slot in board["slots"]) < 72

    plan = plan_defaults(ready, run_id)
    assert len(plan["strips"]) == 8
    assert all(0.0 <= strip["p_over"] <= 1.0 for strip in plan["strips"])
    conditions = [strip["condition"] for strip in plan["strips"]]
    assert len(set(conditions)) < len(conditions)  # 演示数据自带同工况碰撞
    selected = [item for item in plan["items"] if item["decision"] == "selected"]
    rejected = [item for item in plan["items"] if item["decision"] == "rejected"]
    assert len(selected) + len(rejected) == 8
    assert len({item["slot_id"] for item in selected}) == len(selected)
    conditions_used = [item["condition"] for item in selected]
    assert len(conditions_used) == len(set(conditions_used))  # 同工况至多一张
    assert all(item["reason"] for item in plan["items"])
    assert plan["pool"]["open"] >= len(selected)


def test_booking_is_atomic_idempotent_and_replans_on_collision(ready):
    client, auth, run_id = ready
    plan = plan_defaults(ready, run_id)
    strips = [{"sample_id": s["sample_id"], "condition": s["condition"], "booths": s["booths"]}
              for s in plan["strips"]]

    first_key = str(uuid.uuid4())
    first = client.post("/api/retest/orders", headers=auth, json={
        "key": first_key, "run_id": run_id, "slot_date": DAY, "team": "甲班", "strips": strips,
    })
    assert first.status_code == 201, first.text
    first_order = first.json()
    assert not first_order["replayed"]
    assert first_order["selected"] > 0

    # 断线重试同一预约号：不重复占位
    replay = client.post("/api/retest/orders", headers=auth, json={
        "key": first_key, "run_id": run_id, "slot_date": DAY, "team": "甲班", "strips": strips,
    })
    assert replay.status_code == 201
    assert replay.json()["replayed"]
    board = client.get(f"/api/retest/booths?date={DAY}", headers=auth).json()
    booked = [slot for slot in board["slots"] if slot["sample_id"]]
    assert len(booked) == first_order["selected"]

    # 另一班组撞期：已排定的照常，第二单按剩余空档重选
    second_key = str(uuid.uuid4())
    second = client.post("/api/retest/orders", headers=auth, json={
        "key": second_key, "run_id": run_id, "slot_date": DAY, "team": "乙班", "strips": strips,
    })
    assert second.status_code == 201, second.text
    second_order = second.json()
    first_slots = {item["slot_id"] for item in first_order["items"] if item["decision"] == "selected"}
    second_slots = {item["slot_id"] for item in second_order["items"] if item["decision"] == "selected"}
    assert not first_slots & second_slots
    board = client.get(f"/api/retest/booths?date={DAY}", headers=auth).json()
    booked = [slot for slot in board["slots"] if slot["sample_id"]]
    assert len(booked) == first_order["selected"] + second_order["selected"]
    teams = {slot["team"] for slot in booked}
    assert teams == {"甲班", "乙班"}

    orders = client.get(f"/api/retest/orders?date={DAY}", headers=auth).json()
    assert {order["key"] for order in orders} == {first_key, second_key}
    fetched = client.get(f"/api/retest/orders/{first_key}", headers=auth).json()
    assert fetched["selected"] == first_order["selected"]
    assert all(item["reason"] for item in fetched["items"])


def test_slot_toggle_and_permissions(ready):
    client, auth, _ = ready
    board = client.get(f"/api/retest/booths?date={DAY}", headers=auth).json()
    booked = next(slot for slot in board["slots"] if slot["sample_id"])
    denied = client.post(f"/api/retest/slots/{booked['id']}", headers=auth, json={"is_open": False})
    assert denied.status_code == 409

    open_slot = next(slot for slot in board["slots"] if slot["is_open"] and not slot["sample_id"])
    closed = client.post(f"/api/retest/slots/{open_slot['id']}", headers=auth, json={"is_open": False})
    assert closed.status_code == 200 and not closed.json()["is_open"]
    reopened = client.post(f"/api/retest/slots/{open_slot['id']}", headers=auth, json={"is_open": True})
    assert reopened.json()["is_open"]

    viewer_token = client.post("/api/auth/login", json={"email": "viewer@demo.local", "password": PASSWORD}).json()["token"]
    viewer = {"Authorization": "Bearer " + viewer_token}
    assert client.get(f"/api/retest/booths?date={DAY}", headers=viewer).status_code == 200
    forbidden = client.post(f"/api/retest/slots/{open_slot['id']}", headers=viewer, json={"is_open": False})
    assert forbidden.status_code == 403
    forbidden = client.post("/api/retest/orders", headers=viewer, json={
        "key": str(uuid.uuid4()), "run_id": ready[2], "slot_date": DAY, "team": "甲班",
        "strips": [{"sample_id": "JG-P01", "condition": "低湿·高墨", "booths": ["JG-T01"]}],
    })
    assert forbidden.status_code == 403


def test_validation(ready):
    client, auth, run_id = ready
    bad_date = client.post("/api/retest/plan", headers=auth, json={
        "run_id": run_id, "slot_date": "2026/11/25", "strips": None,
    })
    assert bad_date.status_code == 422
    unknown_sample = client.post("/api/retest/plan", headers=auth, json={
        "run_id": run_id, "slot_date": DAY,
        "strips": [{"sample_id": "JG-X99", "condition": "高湿·高墨", "booths": ["JG-T01"]}],
    })
    assert unknown_sample.status_code == 422
    unknown_booth = client.post("/api/retest/plan", headers=auth, json={
        "run_id": run_id, "slot_date": DAY,
        "strips": [{"sample_id": "JG-P01", "condition": "低湿·高墨", "booths": ["JG-T99"]}],
    })
    assert unknown_booth.status_code == 422
    missing_run = client.post("/api/retest/plan", headers=auth, json={
        "run_id": str(uuid.uuid4()), "slot_date": DAY, "strips": None,
    })
    assert missing_run.status_code == 404
