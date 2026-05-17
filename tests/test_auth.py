from __future__ import annotations

from fastapi.testclient import TestClient

from edgeviewer.center import create_app
from edgeviewer.config import CenterSettings


def test_dashboard_api_requires_bearer_token(tmp_path):
    app = create_app(
        CenterSettings(
            db_path=tmp_path / "edgeviewer.db",
            dashboard_token="dash",
            edge_token="edge",
            frontend_dist=tmp_path / "dist",
        )
    )

    with TestClient(app) as client:
        assert client.get("/api/nodes").status_code == 401
        assert client.get("/api/nodes", headers={"Authorization": "Bearer wrong"}).status_code == 403
        assert client.get("/api/nodes", headers={"Authorization": "Bearer dash"}).status_code == 200
