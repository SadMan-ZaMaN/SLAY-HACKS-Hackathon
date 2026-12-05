from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_health():
    assert client.get("/api/health").json() == {"status": "ok"}


def test_style_includes_total_smv():
    body = client.get("/api/style").json()
    assert body["id"] == "polo-basic"
    assert body["total_smv"] == 10.32


def test_line_returns_standard_plan_metrics():
    body = client.get("/api/line").json()
    assert len(body["line"]["workers"]) == 43
    metrics = body["standard_plan_metrics"]
    assert metrics["output_per_hour"] > 0
    assert len(metrics["capacities"]) == 33
