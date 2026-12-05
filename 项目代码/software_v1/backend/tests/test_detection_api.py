from __future__ import annotations

from datetime import datetime, timezone

import pytest

pytest.importorskip("fastapi")
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool
from sqlalchemy.orm import Session

from app.api import routes
from app.db.base import Base
from app.db.session import get_db
from app.main import app
from app.models import ModelVersion, SysUser
from app.security import hash_password
from app.services.detection import DetectionService
from app.ml.adapter import PredictionResult


class FakeAdapter:
    def predict(self, request):
        return PredictionResult(
            authenticity="real",
            authenticity_scores={"real": 0.9, "fake": 0.1},
            threshold=0.5,
            confidence=0.8,
            semantic_authenticity_scores={"real": 0.8, "fake": 0.2},
            semantic_scores={"real": 0.8, "misleading": 0.1, "exaggerated": 0.05, "advertising": 0.05},
            semantic_type="real",
            behavior_scores={"normal": 0.0, "review_manipulation": 0.0, "crowdturfing": 0.0, "bot_like": 0.0, "insufficient_evidence": 1.0},
            behavior_normality_scores={"normal": 0.5, "abnormal": 0.5},
            behavior_type="insufficient_evidence",
            behavior_available=False,
            history_length=0,
            semantic_weight=1.0,
            behavior_weight=0.0,
            weight_summary="semantic dominant",
            risk_source="real",
            action="keep",
            route="run_fusion",
            reason="mandatory_semantic_behavior_fusion",
        )


@pytest.fixture()
def client(monkeypatch):
    monkeypatch.setenv("JWT_SECRET_KEY", "test-only-secret-with-sufficient-length")
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    db = Session(engine)
    db.add(ModelVersion(
        version="v1.0.0",
        model_name="albert-gru-fusion",
        checkpoint_path="/controlled/cascade_fusion_best.pt",
        checkpoint_sha256="a" * 64,
        tokenizer_name="local-albert",
        config_json={},
        dataset_manifest_json={},
        is_active=True,
    ))
    db.add(SysUser(username="reviewer", password_hash=hash_password("test-password"), role="reviewer", status="active"))
    db.add(SysUser(username="admin", password_hash=hash_password("admin-password"), role="admin", status="active"))
    db.commit()

    def override_db():
        yield db

    app.dependency_overrides[get_db] = override_db
    with TestClient(app) as test_client:
        app.state.model_adapter = FakeAdapter()
        app.state.model_error = None
        yield test_client
    app.dependency_overrides.clear()
    db.close()
    engine.dispose()


def payload(review_id: str, text: str = "A review"):
    return {
        "review_id": review_id,
        "user_id": "user-1",
        "prod_id": "product-1",
        "rating": 4.0,
        "date": datetime(2026, 8, 1, tzinfo=timezone.utc).isoformat(),
        "text": text,
    }


def auth_headers(client):
    response = client.post("/api/v1/auth/login", json={"username": "reviewer", "password": "test-password"})
    assert response.status_code == 200
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def admin_headers(client):
    response = client.post("/api/v1/auth/login", json={"username": "admin", "password": "admin-password"})
    assert response.status_code == 200
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def test_single_detection_route_returns_result_and_task(client):
    headers = auth_headers(client)
    response = client.post("/api/v1/detections", json=payload("r1"), headers=headers)
    assert response.status_code == 202
    body = response.json()
    assert body["task"]["status"] == "succeeded"
    assert body["result"]["behavior_type"] == "insufficient_evidence"

    status = client.get(f"/api/v1/detections/{body['task']['task_id']}", headers=headers)
    assert status.status_code == 200
    assert status.json()["completed_count"] == 1


def test_batch_detection_route_returns_one_task(client):
    headers = auth_headers(client)
    response = client.post(
        "/api/v1/detections/batch",
        json={"items": [payload("r1"), payload("r2", "Second review")]},
        headers=headers,
    )
    assert response.status_code == 202
    body = response.json()
    assert body["status"] == "pending"
    status = client.get(f"/api/v1/detections/{body['task_id']}", headers=headers)
    assert status.json()["total_count"] == 2
    assert status.json()["completed_count"] == 0


def test_authenticated_results_return_review_date_and_typed_explanation(client):
    headers = auth_headers(client)
    request = payload("detail-1")
    review_date = datetime.fromisoformat(request["date"]).date().isoformat()
    submitted = client.post("/api/v1/detections/single", json=request, headers=headers).json()
    result_id = submitted["result"]["result_id"]

    listed = client.get("/api/v1/results", headers=headers)
    assert listed.status_code == 200
    item, = listed.json()["items"]
    assert item["result_id"] == result_id
    assert item["review_date"] == review_date

    response = client.get(f"/api/v1/results/{result_id}", headers=headers)
    assert response.status_code == 200
    body = response.json()
    assert body["result_id"] == result_id
    assert body["task_id"] == submitted["task"]["task_id"]
    assert body["review_date"] == review_date
    assert body["explanation"]["behavior"]["selected_type"] == "insufficient_evidence"
    assert len(body["explanation"]["limitations"]) == 4


def test_result_detail_requires_authentication_and_returns_404(client):
    assert client.get("/api/v1/results/999999").status_code == 401
    response = client.get("/api/v1/results/999999", headers=auth_headers(client))
    assert response.status_code == 404
    assert response.json()["detail"] == "result not found"


def test_task_report_creation_and_downloads(client):
    headers = auth_headers(client)
    submitted = client.post("/api/v1/detections/single", json=payload("report-1"), headers=headers).json()
    created = client.post("/api/v1/reports", json={"task_id": submitted["task"]["task_id"]}, headers=headers)
    assert created.status_code == 200
    report_id = created.json()["report_id"]
    assert isinstance(report_id, int)
    json_download = client.get(f"/api/v1/reports/{report_id}/download?format=json", headers=headers)
    csv_download = client.get(f"/api/v1/reports/{report_id}/download?format=csv", headers=headers)
    assert json_download.status_code == 200
    assert json_download.json()["total_count"] == 1
    assert csv_download.status_code == 200
    assert csv_download.headers["content-type"].startswith("text/csv")
    assert "metric,value" in csv_download.text


def test_detection_submission_requires_authentication(client):
    assert client.post("/api/v1/detections", json=payload("private-1")).status_code == 401


def test_model_switching_requires_admin_and_is_disabled_in_v1(client):
    version = "v1.0.0"
    reviewer = client.post(
        f"/api/v1/models/{version}/activate", headers=auth_headers(client)
    )
    assert reviewer.status_code == 403
    admin = client.post(
        f"/api/v1/models/{version}/activate", headers=admin_headers(client)
    )
    assert admin.status_code == 409
    assert "disabled" in admin.json()["detail"]


def test_login_updates_last_login_and_current_user(client):
    headers = auth_headers(client)
    response = client.get("/api/v1/auth/me", headers=headers)
    assert response.status_code == 200
    assert response.json()["username"] == "reviewer"
    assert response.json()["last_login_at"] is not None


def test_password_change_validates_current_password_and_allows_new_login(client):
    headers = auth_headers(client)
    rejected = client.put("/api/v1/auth/password", json={"current_password": "wrong", "new_password": "new-password"}, headers=headers)
    assert rejected.status_code == 400
    changed = client.put("/api/v1/auth/password", json={"current_password": "test-password", "new_password": "new-password"}, headers=headers)
    assert changed.status_code == 204
    assert client.post("/api/v1/auth/login", json={"username": "reviewer", "password": "new-password"}).status_code == 200


def test_only_admin_can_create_limited_role_users(client):
    request = {"username": "new-reviewer", "display_name": "New Reviewer", "password": "initial-password", "role": "reviewer"}
    assert client.post("/api/v1/users", json=request, headers=auth_headers(client)).status_code == 403
    created = client.post("/api/v1/users", json=request, headers=admin_headers(client))
    assert created.status_code == 201
    assert created.json()["role"] == "reviewer"
    assert client.post("/api/v1/users", json=request, headers=admin_headers(client)).status_code == 409
    request["username"] = "new-admin"
    request["role"] = "admin"
    assert client.post("/api/v1/users", json=request, headers=admin_headers(client)).status_code == 422
