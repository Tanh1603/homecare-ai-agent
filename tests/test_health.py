from fastapi.testclient import TestClient

from homecare_ai.main import app


def test_health_liveness() -> None:
    with TestClient(app) as client:
        response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
