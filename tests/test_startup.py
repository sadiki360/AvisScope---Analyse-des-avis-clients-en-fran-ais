from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_home_renders_french_html() -> None:
    response = client.get("/")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    assert '<html lang="fr">' in response.text
    assert "<h1>AvisScope</h1>" in response.text


def test_health_returns_application_status() -> None:
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
