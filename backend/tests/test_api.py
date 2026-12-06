from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_health():
    assert client.get("/api/health").json() == {"status": "ok"}


def test_style_includes_total_smv():
    body = client.get("/api/style").json()
    assert body["id"] == "polo-basic"
    assert body["total_smv"] == 10.32


def test_plan_with_absences_returns_all_four_views():
    body = client.post("/api/plan", json={"absent": ["W05", "W17"], "max_moves": 4}).json()
    assert body["usual_full_line"]["output_per_hour"] > 0
    assert body["usual_after_absence"]["output_per_hour"] <= body["usual_full_line"]["output_per_hour"]
    assert len(body["optimized"]["moves"]) <= 4
    assert body["optimized"]["metrics"]["output_per_hour"] >= body["quick_fix"]["metrics"]["output_per_hour"]


def test_plan_rejects_unknown_workers():
    response = client.post("/api/plan", json={"absent": ["W99"]})
    assert response.status_code == 422
    assert "W99" in response.json()["detail"]


def test_line_returns_standard_plan_metrics():
    body = client.get("/api/line").json()
    assert len(body["line"]["workers"]) == 43
    metrics = body["standard_plan_metrics"]
    assert metrics["output_per_hour"] > 0
    assert len(metrics["capacities"]) == 33
