from __future__ import annotations

from pathlib import Path
from fastapi.testclient import TestClient

from app.api import routes
from app.jobs.controller import JobController
from app.main import app
from app.repositories.sqlite_repo import SQLiteRepository


def test_api_auth_farm_job_lifecycle_and_ledgers(tmp_path: Path, monkeypatch) -> None:
    # Isolate test database so pytest never pollutes the developer's local SQLite DB
    test_repo = SQLiteRepository(db_path=tmp_path / "test_api.db")
    test_controller = JobController(repo=test_repo, model_registry=routes.model_registry)
    monkeypatch.setattr(routes, "repo", test_repo)
    monkeypatch.setattr(routes, "controller", test_controller)

    client = TestClient(app)

    # 1. Login with seeded demo user
    r = client.post("/api/auth/login", json={"email": "demo@agrinexus.local", "password": "AgriNexus2026!"})
    assert r.status_code == 200
    token = r.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    # 2. List seeded sample farms (exactly 6 unique starter farms + 1 sample account) + generate a random farm
    farms_resp = client.get("/api/farms", headers=headers)
    assert farms_resp.status_code == 200
    assert len(farms_resp.json()) == 6
    assert len({f["name"] for f in farms_resp.json()}) == 6
    sample_farm_id = next(
        f["id"]
        for f in farms_resp.json()
        if f["source_type"] == "sample" and "6 Zones" in f["name"]
    )

    rand_resp = client.post("/api/farms/random", json={"seed": 777, "num_fields": 3}, headers=headers)
    assert rand_resp.status_code == 201
    assert len(rand_resp.json()["fields"]) == 3

    # 3. Inspect coverage check
    cov_resp = client.get(f"/api/farms/{sample_farm_id}/coverage-check", headers=headers)
    assert cov_resp.status_code == 200
    assert len(cov_resp.json()["fields"]) == 6

    # 4. Create & run fast simulation job with 1 faulty sensor + rainfall event
    farm_detail = client.get(f"/api/farms/{sample_farm_id}", headers=headers).json()
    first_sm = next(s for s in farm_detail["sensors"] if s["sensor_type"] == "soil_moisture")

    job_resp = client.post(
        "/api/jobs",
        json={
            "farm_id": sample_farm_id,
            "name": "API Integration 3-Day Fault & Rain Test",
            "algorithm": "proposed",
            "duration_days": 3,
            "tick_minutes": 15,
            "initial_water_budget_l": 1000.0,
            "fault_config": [{"sensor_id": first_sm["id"], "fault_type": "spike", "start_tick": 4, "end_tick": 40, "severity": 1.4}],
            "weather_events": [{"start_tick": 12, "end_tick": 24, "condition": "heavy_rain", "rainfall_mm_per_hour": 18.0, "unexpected": True}],
            "start_immediately": True,
            "fast_mode": True,
        },
        headers=headers,
    )
    assert job_resp.status_code == 201
    job_id = job_resp.json()["job"]["id"]
    assert job_resp.json()["job"]["status"] == "Completed"

    # 5. Verify results, ledgers, faults, operational summary, and CSV export
    res_resp = client.get(f"/api/jobs/{job_id}/results", headers=headers)
    assert res_resp.status_code == 200
    res = res_resp.json()
    assert res["metrics"]["ledger_reconciliation"]["is_reconciled"] is True
    assert len(res["field_summaries"]) == 6

    tank_resp = client.get(f"/api/jobs/{job_id}/ledger/tank", headers=headers)
    assert tank_resp.status_code == 200
    assert len(tank_resp.json()["entries"]) >= 1

    faults_resp = client.get(f"/api/jobs/{job_id}/faults", headers=headers)
    assert faults_resp.status_code == 200
    assert len(faults_resp.json()) >= 1
    first_fault_id = faults_resp.json()[0]["id"]
    ack_resp = client.patch(f"/api/jobs/{job_id}/faults/{first_fault_id}", json={"status": "Acknowledged"}, headers=headers)
    assert ack_resp.status_code == 200
    assert ack_resp.json()["status"] == "Acknowledged"
    ver_resp = client.patch(f"/api/jobs/{job_id}/faults/{first_fault_id}", json={"status": "Under Verification"}, headers=headers)
    assert ver_resp.status_code == 200
    res_f = client.patch(f"/api/jobs/{job_id}/faults/{first_fault_id}", json={"status": "Resolved"}, headers=headers)
    assert res_f.status_code == 200
    # Injecting live fault on Completed job returns clear 400
    comp_inj = client.post(
        f"/api/jobs/{job_id}/events/fault",
        json={"sensor_id": first_sm["id"], "fault_type": "spike", "start_tick": 0, "end_tick": 10, "severity": 1.2},
        headers=headers,
    )
    assert comp_inj.status_code == 400

    ops_resp = client.get(f"/api/jobs/{job_id}/operational-summary", headers=headers)
    assert ops_resp.status_code == 200
    assert ops_resp.json()["q3_field_count"] == 6

    csv_resp = client.get(f"/api/jobs/{job_id}/export/csv", headers=headers)
    assert csv_resp.status_code == 200
    assert "field_name" in csv_resp.text

    # 6. Verify Job update + delete CRUD
    rename_resp = client.patch(f"/api/jobs/{job_id}", json={"name": "Renamed Reliability Trial"}, headers=headers)
    assert rename_resp.status_code == 200
    assert rename_resp.json()["name"] == "Renamed Reliability Trial"

    dup_resp = client.post(f"/api/jobs/{job_id}/duplicate", headers=headers)
    assert dup_resp.status_code == 201
    dup_id = dup_resp.json()["id"]
    del_job_resp = client.delete(f"/api/jobs/{dup_id}", headers=headers)
    assert del_job_resp.status_code == 200
    assert client.get(f"/api/jobs/{dup_id}", headers=headers).status_code == 404

    # 7. Verify User Account CRUD (register -> read -> update -> delete)
    reg_resp = client.post(
        "/api/auth/register",
        json={"email": "crud_tester@agrinexus.local", "password": "Password123!", "full_name": "CRUD Tester"},
    )
    assert reg_resp.status_code == 201
    u_headers = {"Authorization": f"Bearer {reg_resp.json()['access_token']}"}
    upd_resp = client.patch("/api/auth/me", json={"full_name": "Updated Researcher"}, headers=u_headers)
    assert upd_resp.status_code == 200
    assert upd_resp.json()["user"]["full_name"] == "Updated Researcher"
    del_me_resp = client.delete("/api/auth/me", headers=u_headers)
    assert del_me_resp.status_code == 200
    assert client.get("/api/auth/me", headers=u_headers).status_code in (401, 404)
