"""健康检查测试：GET /health 返回 200。"""
from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_health_check_returns_200() -> None:
    """健康检查端点应返回 200 与 ok 状态。"""
    response = client.get("/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["service"] == "creatorflow-backend"
