"""The server also serves the built app (step 9.1): pages, files from the build, and API paths kept apart."""

import pytest
from fastapi.testclient import TestClient

import app.main as main
from app.main import app

client = TestClient(app)

INDEX = "<!doctype html><title>LineSathi</title>"


@pytest.fixture
def built(tmp_path, monkeypatch):
    """A tiny stand-in for frontend/dist, so the tests don't need npm run build."""
    (tmp_path / "assets").mkdir()
    (tmp_path / "index.html").write_text(INDEX, encoding="utf-8")
    (tmp_path / "favicon.svg").write_text("<svg/>", encoding="utf-8")
    (tmp_path / "assets" / "index-abc123.js").write_text("console.log(1)", encoding="utf-8")
    (tmp_path.parent / "secret.txt").write_text("not for the browser", encoding="utf-8")
    monkeypatch.setattr(main, "FRONTEND_DIST", tmp_path)
    return tmp_path


@pytest.mark.parametrize("page", ["/", "/hour", "/order", "/safeguards", "/no-such-page"])
def test_every_page_path_gets_the_app(built, page):
    """A reload on /hour, or a link to it, must get index.html; the app's router then shows the page."""
    response = client.get(page)
    assert response.status_code == 200
    assert response.text == INDEX
    assert response.headers["cache-control"] == "no-cache"


def test_built_files_are_sent_as_they_are(built):
    response = client.get("/assets/index-abc123.js")
    assert response.status_code == 200
    assert response.text == "console.log(1)"
    assert "immutable" in response.headers["cache-control"]
    favicon = client.get("/favicon.svg")
    assert favicon.text == "<svg/>"
    assert favicon.headers["cache-control"] == "no-cache"


def test_the_api_still_answers_first(built):
    assert client.get("/api/health").json() == {"status": "ok"}


@pytest.mark.parametrize("path", ["/api/no-such-route", "/api", "/api/days/2026-12-14/nothing"])
def test_an_unknown_api_path_is_a_404_not_a_web_page(built, path):
    response = client.get(path)
    assert response.status_code == 404
    assert response.headers["content-type"].startswith("application/json")


def test_a_path_cannot_climb_out_of_the_build(built):
    response = client.get("/..%2Fsecret.txt")
    assert "not for the browser" not in response.text


def test_without_a_build_pages_say_how_to_build_it(tmp_path, monkeypatch):
    monkeypatch.setattr(main, "FRONTEND_DIST", tmp_path / "missing")
    response = client.get("/hour")
    assert response.status_code == 404
    assert "npm run build" in response.json()["detail"]
    assert client.get("/api/health").status_code == 200
