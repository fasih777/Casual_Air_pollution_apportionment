from fastapi.testclient import TestClient
from backend.api import app

client = TestClient(app)

def test_health():
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}

def test_ready():
    response = client.get("/ready")
    assert response.status_code == 200
    assert response.json() == {"status": "ready"}

def test_air_quality_missing_params():
    response = client.get("/api/v1/air-quality")
    assert response.status_code == 422

def test_history_missing_params():
    response = client.get("/api/v1/history")
    assert response.status_code == 422

def test_air_quality_invalid_coordinates():
    response = client.get("/api/v1/air-quality?latitude=200&longitude=0")
    assert response.status_code == 422
