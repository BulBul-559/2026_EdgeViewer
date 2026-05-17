from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(slots=True)
class CenterSettings:
    host: str = "0.0.0.0"
    port: int = 8000
    db_path: Path = Path("data/edgeviewer.db")
    dashboard_token: str = "dev-dashboard-token"
    edge_token: str = "dev-edge-token"
    retention_days: int = 7
    offline_timeout_seconds: int = 20
    frontend_dist: Path = Path("frontend/dist")

    @classmethod
    def from_env(cls) -> "CenterSettings":
        return cls(
            db_path=Path(os.getenv("EDGEVIEWER_DB_PATH", "data/edgeviewer.db")),
            dashboard_token=os.getenv("DASHBOARD_TOKEN", "dev-dashboard-token"),
            edge_token=os.getenv("EDGE_TOKEN", "dev-edge-token"),
            retention_days=int(os.getenv("EDGEVIEWER_RETENTION_DAYS", "7")),
            offline_timeout_seconds=int(os.getenv("EDGEVIEWER_OFFLINE_TIMEOUT_SECONDS", "20")),
        )
