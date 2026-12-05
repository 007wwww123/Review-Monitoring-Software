"""Contract tests for the frozen D3 Hollenbeck account-risk demo."""
from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

lgb = pytest.importorskip("lightgbm")
np = pytest.importorskip("numpy")
pytest.importorskip("scipy")

from fastapi.testclient import TestClient
from scipy.special import expit, logit
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.db.base import Base
from app.db.session import get_db
from app.main import app
from app.ml.adapter import AccountOutsideSnapshot
from app.ml.d3 import D3Scorer, FEATURE_COUNT
from app.ml.d3_runtime import DEMO_SOURCE, D3DemoAdapter
from app.ml.loader import ModelLoadError
from app.models import DetectionTask, ModelVersion, SysUser
from app.security import hash_password
from app.schemas.detection import SingleDetectionRequest
from app.schemas.explanation import AccountRiskExplanation
from app.services.detection import DetectionService
from app.services.worker import BatchDetectionWorker


UID = "A" * 64
OTHER_UID = "B" * 64
THRESHOLD = 0.8204679102935399
PRODUCT_COEFFICIENTS = {"B00003008E": 0.6, "B00004OCJQ": -0.2}


def _write_d3_artifacts(directory: Path, *, threshold: float = THRESHOLD) -> None:
    rng = np.random.default_rng(2026)
    x = rng.normal(size=(240, FEATURE_COUNT))
    y = (x[:, 0] + 0.4 * x[:, 1] + rng.normal(scale=0.5, size=240) > 0).astype(int)
    if len(set(y)) != 2:
        y[:2] = [0, 1]
    classifier = lgb.LGBMClassifier(
        n_estimators=6,
        learning_rate=0.1,
        num_leaves=3,
        min_child_samples=10,
        random_state=2026,
        verbose=-1,
    )
    classifier.fit(x, y)
    classifier.booster_.save_model(str(directory / "lightgbm.txt"))
    (directory / "calibration.json").write_text(json.dumps({
        "seed": 2026,
        "scoring_unit": "reviewer",
        "threshold": threshold,
        "product_logit_weight": 0.5,
        "product_coefficients": PRODUCT_COEFFICIENTS,
    }), encoding="utf-8")
    keys = [sha256(UID.encode()).hexdigest(), sha256(OTHER_UID.encode()).hexdigest()]
    np.savez_compressed(
        directory / "accounts.npz",
        keys=keys,
        features=rng.normal(size=(2, FEATURE_COUNT)),
        cold=np.array([False, True]),
        products=[json.dumps(["B00003008E", "B00004OCJQ"]), json.dumps(["B00004OCJQ"])],
    )


@pytest.fixture()
def d3_directory(tmp_path: Path) -> Path:
    _write_d3_artifacts(tmp_path)
    return tmp_path


def test_scorer_applies_product_adjustment_and_respects_strict_cold(d3_directory: Path):
    scorer = D3Scorer(d3_directory)
    features = np.zeros(FEATURE_COUNT)
    products = ["B00003008E", "B00004OCJQ"]

    warm = scorer.score(features, products, strict_cold=False)
    expected_effect = 0.5 * sum(PRODUCT_COEFFICIENTS.values()) / len(products)
    assert warm.product_logit_adjustment == pytest.approx(expected_effect)
    assert warm.score == pytest.approx(expit(logit(warm.base_score) + expected_effect))
    assert warm.flagged == (warm.score >= THRESHOLD)

    cold = scorer.score(features, products, strict_cold=True)
    assert cold.product_logit_adjustment == 0.0
    assert cold.score == pytest.approx(cold.base_score)

    unseen = scorer.score(features, ["NOT-A-TRAINING-PRODUCT"], strict_cold=False)
    assert unseen.product_logit_adjustment == 0.0
    assert unseen.score == pytest.approx(unseen.base_score)


def test_scorer_rejects_wrong_shape_or_non_finite_features(d3_directory: Path):
    scorer = D3Scorer(d3_directory)
    with pytest.raises(ValueError, match="466"):
        scorer.score(np.zeros(FEATURE_COUNT - 1), ["B00003008E"], strict_cold=False)
    features = np.zeros(FEATURE_COUNT)
    features[0] = np.nan
    with pytest.raises(ValueError, match="466"):
        scorer.score(features, ["B00003008E"], strict_cold=False)
    with pytest.raises(ValueError, match="product"):
        scorer.score(np.zeros(FEATURE_COUNT), [], strict_cold=False)


def test_scorer_rejects_tampered_calibration(tmp_path: Path):
    _write_d3_artifacts(tmp_path, threshold=0.5)
    with pytest.raises(ModelLoadError, match="D3 model or calibration contract"):
        D3Scorer(tmp_path)


def test_adapter_scores_only_known_accounts_and_returns_account_risk(d3_directory: Path):
    adapter = D3DemoAdapter(d3_directory)
    assert adapter.loaded_model.model_version.startswith("d3-hollenbeck-")
    assert adapter.contains(UID)
    assert not adapter.contains("unknown-account")

    result = adapter.predict(SimpleNamespace(user_id=UID))
    assert result.route == "account_risk"
    assert result.reason == "hollenbeck_account_snapshot"
    assert result.semantic_type == "uncertain"
    assert result.behavior_type == "insufficient_evidence"
    assert result.account_risk is not None
    assert result.account_risk["source"] == DEMO_SOURCE
    assert result.account_risk["flagged"] == (result.authenticity == "fake")
    assert result.account_risk["score"] == pytest.approx(result.confidence if result.authenticity == "fake" else 1 - result.confidence)
    assert len(result.limitations) == 4

    with pytest.raises(AccountOutsideSnapshot, match="Hollenbeck"):
        adapter.predict(SimpleNamespace(user_id="unknown-account"))


def test_adapter_fingerprint_is_stable_and_snapshot_shape_is_checked(d3_directory: Path):
    first = D3DemoAdapter(d3_directory)
    second = D3DemoAdapter(d3_directory)
    assert first.loaded_model.model_version == second.loaded_model.model_version
    assert first.loaded_model.checkpoint_sha256 == second.loaded_model.checkpoint_sha256

    bad = d3_directory / "bad"
    bad.mkdir()
    (bad / "lightgbm.txt").write_bytes((d3_directory / "lightgbm.txt").read_bytes())
    (bad / "calibration.json").write_bytes((d3_directory / "calibration.json").read_bytes())
    np.savez_compressed(
        bad / "accounts.npz",
        keys=[sha256(UID.encode()).hexdigest()],
        features=np.zeros((2, FEATURE_COUNT)),
        cold=np.array([False, True]),
        products=[json.dumps(["B00003008E"]), json.dumps(["B00004OCJQ"])],
    )
    with pytest.raises(ModelLoadError, match="D3 feature snapshot"):
        D3DemoAdapter(bad)


def test_d3_explanation_schema_accepts_adapter_payload(d3_directory: Path):
    result = D3DemoAdapter(d3_directory).predict(SimpleNamespace(user_id=UID))
    explanation = AccountRiskExplanation(
        schema_version="explanation.d3",
        account_risk=result.account_risk,
        limitations=result.limitations,
    )
    assert explanation.account_risk.threshold == THRESHOLD


@pytest.fixture()
def d3_session(d3_directory: Path):
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    db = Session(engine)
    adapter = D3DemoAdapter(d3_directory)
    loaded = adapter.loaded_model
    db.add(ModelVersion(
        version=loaded.model_version,
        model_name="D3 reviewer risk",
        checkpoint_path=str(loaded.checkpoint_path),
        checkpoint_sha256=loaded.checkpoint_sha256,
        tokenizer_name="not_applicable",
        config_json={},
        dataset_manifest_json={},
        is_active=True,
    ))
    db.commit()
    yield db, adapter
    db.close()
    engine.dispose()


def test_d3_batch_worker_keeps_known_accounts_and_fails_unknown(d3_session):
    db, adapter = d3_session
    response = DetectionService(db, adapter).submit_batch(
        [
            SingleDetectionRequest(**_payload(UID, "d3-batch-known")),
            SingleDetectionRequest(**_payload("not-in-snapshot", "d3-batch-missing")),
        ],
        created_by=None,
    )
    assert BatchDetectionWorker(db, adapter).run_once() is True
    task = db.query(DetectionTask).filter(DetectionTask.task_no == str(response.task_id)).one()
    assert task.status == "partial"
    assert task.success_count == 1
    assert task.failed_count == 1
    assert "Hollenbeck" in (task.error_message or "")


@pytest.fixture()
def d3_client(monkeypatch, d3_directory: Path):
    monkeypatch.setenv("JWT_SECRET_KEY", "test-only-secret-with-sufficient-length")
    for name in ("DATABASE_URL", "D3_DEMO_DIRECTORY", "MODEL_CONFIG_PATH",
                 "MODEL_CHECKPOINT_PATH", "MODEL_MANIFEST_PATH"):
        monkeypatch.delenv(name, raising=False)
    adapter = D3DemoAdapter(d3_directory)
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    db = Session(engine)
    loaded = adapter.loaded_model
    db.add(ModelVersion(
        version=loaded.model_version,
        model_name="D3 reviewer risk",
        checkpoint_path=str(loaded.checkpoint_path),
        checkpoint_sha256=loaded.checkpoint_sha256,
        tokenizer_name="not_applicable",
        config_json={},
        dataset_manifest_json={},
        is_active=True,
    ))
    db.add(SysUser(username="reviewer", password_hash=hash_password("test-password"), role="reviewer", status="active"))
    db.commit()

    def override_db():
        yield db

    app.dependency_overrides[get_db] = override_db
    with TestClient(app) as client:
        app.state.model_adapter = adapter
        app.state.model_error = None
        yield client
    app.dependency_overrides.clear()
    db.close()
    engine.dispose()


def _payload(user_id: str, review_id: str) -> dict:
    return {
        "review_id": review_id,
        "user_id": user_id,
        "prod_id": "B00003008E",
        "rating": 5.0,
        "date": datetime(2026, 8, 1, tzinfo=timezone.utc).isoformat(),
        "text": "demo text is persisted but does not change D3 account scoring",
    }


def _headers(client: TestClient) -> dict[str, str]:
    response = client.post(
        "/api/v1/auth/login",
        json={"username": "reviewer", "password": "test-password"},
    )
    assert response.status_code == 200
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def test_d3_single_detection_route_and_detail_use_explanation_d3(d3_client: TestClient):
    headers = _headers(d3_client)
    response = d3_client.post("/api/v1/detections", json=_payload(UID, "d3-r1"), headers=headers)
    assert response.status_code == 202
    body = response.json()
    assert body["result"]["model_version"].startswith("d3-hollenbeck-")
    assert body["result"]["account_risk"]["source"] == DEMO_SOURCE

    detail = d3_client.get(f"/api/v1/results/{body['result']['result_id']}", headers=headers)
    assert detail.status_code == 200
    detail_body = detail.json()
    assert detail_body["explanation"]["schema_version"] == "explanation.d3"
    assert detail_body["semantic_type"] == "uncertain"
    assert detail_body["is_proxy_task"] is False
    assert len(detail_body["explanation"]["limitations"]) == 4


def test_d3_outside_snapshot_returns_422(d3_client: TestClient):
    headers = _headers(d3_client)
    response = d3_client.post(
        "/api/v1/detections",
        json=_payload("not-in-snapshot", "d3-missing"),
        headers=headers,
    )
    assert response.status_code == 422
    assert "Hollenbeck" in response.json()["detail"]


def test_account_queue_groups_before_paging_and_shares_saved_decision(d3_client, d3_directory, monkeypatch):
    headers = _headers(d3_client)
    queue_url = "/api/v1/review/accounts"
    assert d3_client.get(queue_url, headers=headers).status_code == 404
    monkeypatch.setenv("D3_DEMO_DIRECTORY", str(d3_directory))
    assert d3_client.get(queue_url).status_code == 401
    assert d3_client.get(queue_url, headers=headers).json()["total"] == 0

    predict = app.state.model_adapter.predict

    def flagged(request):
        original = predict(request)
        return replace(
            original,
            action="review",
            authenticity="fake",
            authenticity_scores={"fake": 0.9, "real": 0.1},
            confidence=0.9,
            account_risk={**original.account_risk, "score": 0.9, "flagged": True},
        )

    monkeypatch.setattr(app.state.model_adapter, "predict", flagged)
    result_ids = []
    for suffix in ("first", "second"):
        response = d3_client.post("/api/v1/detections", json=_payload(UID, f"queue-{suffix}"), headers=headers)
        assert response.status_code == 202
        result_ids.append(response.json()["result"]["result_id"])
    first, second = result_ids
    queue = d3_client.get(queue_url, params={"page_size": 1}, headers=headers).json()
    assert queue["candidate_accounts"] == queue["total"] == 1
    assert queue["candidate_records"] == 2
    account, = queue["items"]
    assert account["record_count"] == 2
    assert account["result_id"] == second
    assert account["risk_level"] == "medium"
    assert account["decision"] is None
    assert d3_client.get(queue_url, params={"page": 2, "page_size": 1}, headers=headers).json()["items"] == []
    filtered = d3_client.get(queue_url, params={"keyword": "queue-first"}, headers=headers).json()
    assert filtered["total"] == 1
    assert filtered["items"][0]["result_id"] == first
    assert filtered["items"][0]["record_count"] == 1
    assert filtered["candidate_records"] == 2

    first_url = f"/api/v1/results/{first}/account-review"
    second_url = f"/api/v1/results/{second}/account-review"
    payload = {"decision": "approved", "action": "keep", "note": "  reviewed  "}
    assert d3_client.get(first_url, headers=headers).json() is None
    assert d3_client.put(first_url, json=payload).status_code == 401
    assert d3_client.put(first_url, json={**payload, "reviewer_id": 99}, headers=headers).status_code == 422
    saved = d3_client.put(first_url, json=payload, headers=headers).json()
    assert saved["reviewer_id"] == 1
    assert saved["note"] == "reviewed"
    assert saved["reviewed_at"]
    assert d3_client.get(second_url, headers=headers).json() == saved
    assert d3_client.get(queue_url, params={"review_status": "pending"}, headers=headers).json()["total"] == 0
    reviewed = d3_client.get(queue_url, params={"review_status": "decided"}, headers=headers).json()
    assert reviewed["items"][0]["decision"] == saved

    updated = d3_client.put(second_url, json={"decision": "rejected", "action": "block"}, headers=headers).json()
    assert d3_client.get(first_url, headers=headers).json() == updated
    assert updated["decision"] == "rejected" and updated["note"] == ""
    detail = d3_client.get(f"/api/v1/results/{second}", headers=headers).json()
    assert detail["action"] == "review"
    assert detail["risk_level"] == "medium"


def test_operator_can_read_but_cannot_write_account_review(d3_client, d3_directory, monkeypatch):
    monkeypatch.setenv("D3_DEMO_DIRECTORY", str(d3_directory))
    headers = _headers(d3_client)
    with next(app.dependency_overrides[get_db]()) as db:
        db.add(SysUser(username="operator", password_hash=hash_password("test-password"), role="operator", status="active"))
        db.commit()
    response = d3_client.post("/api/v1/detections", json=_payload(UID, "operator-case"), headers=headers)
    url = f"/api/v1/results/{response.json()['result']['result_id']}/account-review"
    login = d3_client.post("/api/v1/auth/login", json={"username": "operator", "password": "test-password"})
    operator = {"Authorization": f"Bearer {login.json()['access_token']}"}
    assert d3_client.get(url, headers=operator).status_code == 200
    assert d3_client.put(url, json={"decision": "approved", "action": "keep"}, headers=operator).status_code == 403
    assert d3_client.get(url, headers=headers).json() is None
