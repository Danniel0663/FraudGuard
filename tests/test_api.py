import concurrent.futures
import json
import os
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from uuid import uuid4

import pytest

from fraudguard.dataset import FEATURES


URL = os.getenv("FG_TEST_URL")
pytestmark = pytest.mark.skipif(not URL, reason="FG_TEST_URL must point to a test stack")


def request(path, payload=None, method="GET"):
    data = json.dumps(payload).encode() if payload is not None else None
    req = Request(URL + path, data=data, method=method, headers={"Content-Type": "application/json"})
    try:
        with urlopen(req, timeout=10) as response:
            return response.status, json.load(response)
    except HTTPError as error:
        return error.code, json.load(error)


def test_readiness_and_benchmark():
    code, ready = request("/api/ready")
    assert code == 200
    assert ready["status"] == "ready"
    code, benchmark = request("/api/v1/benchmark")
    assert code == 200
    assert benchmark["model_version"] == ready["model_version"]
    assert all("features" not in prototype for prototype in benchmark["examples"])


def test_review_lifecycle_and_conflicts():
    identifier = str(uuid4())
    payload = {"transaction_id": identifier}
    candidate = "/api/v1/demos/1/evaluate"
    review = f"/api/v1/evaluations/{identifier}/review"
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        first, repeated = list(pool.map(lambda _: request(candidate, payload, "POST"), range(2)))
    assert first == repeated
    code, entry = first
    assert code == 201
    assert entry["decision"] == "review" and entry["review_status"] == "pending"
    assert "features" not in entry and "input_sha256" not in entry
    assert request("/api/v1/demos/0/evaluate", payload, "POST")[0] == 409
    assert any(row["transaction_id"] == identifier for row in request("/api/v1/evaluations?status=pending")[1])
    closure = {"outcome": "legitimate", "note": "Revisión de integración."}
    code, closed = request(review, closure, "PUT")
    assert code == 200 and closed["review_status"] == "legitimate" and closed["reviewed_at"]
    assert request(review, closure, "PUT") == (code, closed)
    assert request(review, closure | {"outcome": "confirmed_fraud"}, "PUT")[0] == 409
    assert closed in request("/api/v1/evaluations?status=legitimate")[1]
    assert all(row["transaction_id"] != identifier for row in request("/api/v1/evaluations?status=pending")[1])


def test_manual_and_regular_evaluations():
    identifier = str(uuid4())
    body = {"transaction_id": identifier, "features": dict.fromkeys(FEATURES, 0.0)}
    assert request("/api/v1/evaluate", body | {"features": {"V1": 0}}, "POST")[0] == 422
    code, record = request("/api/v1/evaluate", body, "POST")
    assert code == 201 and record["transaction_id"] == identifier and record["origin"] == "manual"
    code, regular = request("/api/v1/demos/0/evaluate", {"transaction_id": str(uuid4())}, "POST")
    assert code == 201 and regular["review_status"] == "not_required"
    assert request(f"/api/v1/evaluations/{regular['transaction_id']}/review",
                   {"outcome": "legitimate", "note": "Prueba normal."}, "PUT")[0] == 409
    assert request("/api/v1/summary")[1]["evaluated"] >= 2
