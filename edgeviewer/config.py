from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

import yaml


def _load_yaml(path: Path) -> dict:
    if not path.exists():
        raise FileNotFoundError(f"Config file not found: {path}")
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    if not isinstance(data, dict):
        raise ValueError(f"Config file must contain a mapping: {path}")
    return data


def _path(value: str | Path) -> Path:
    return value if isinstance(value, Path) else Path(value)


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

    @classmethod
    def from_yaml(cls, path: Path) -> "CenterSettings":
        data = _load_yaml(path)
        return cls(
            host=data.get("host", cls.host),
            port=int(data.get("port", cls.port)),
            db_path=_path(data.get("db_path", cls.db_path)),
            dashboard_token=str(data.get("dashboard_token", cls.dashboard_token)),
            edge_token=str(data.get("edge_token", cls.edge_token)),
            retention_days=int(data.get("retention_days", cls.retention_days)),
            offline_timeout_seconds=int(data.get("offline_timeout_seconds", cls.offline_timeout_seconds)),
            frontend_dist=_path(data.get("frontend_dist", cls.frontend_dist)),
        )


@dataclass(slots=True)
class EdgeSettings:
    server_url: str = "ws://127.0.0.1:8000/ws/edge"
    edge_token: str = "dev-edge-token"
    node_id: str | None = None
    node_name: str | None = None
    collection_interval_seconds: float = 5.0
    active_interval_seconds: float = 5.0
    keepalive_interval_seconds: float = 30.0
    cache_path: Path = Path("data/edge-cache.db")
    cache_retention_days: int = 7
    log_path: Path = Path("logs/edge.log")

    @classmethod
    def from_env(cls) -> "EdgeSettings":
        return cls(
            server_url=os.getenv("EDGEVIEWER_SERVER_URL", cls.server_url),
            edge_token=os.getenv("EDGE_TOKEN", cls.edge_token),
            node_id=os.getenv("EDGEVIEWER_NODE_ID"),
            node_name=os.getenv("EDGEVIEWER_NODE_NAME"),
            collection_interval_seconds=float(os.getenv("EDGEVIEWER_COLLECTION_INTERVAL_SECONDS", "5")),
            active_interval_seconds=float(os.getenv("EDGEVIEWER_ACTIVE_INTERVAL_SECONDS", "5")),
            keepalive_interval_seconds=float(os.getenv("EDGEVIEWER_KEEPALIVE_INTERVAL_SECONDS", "30")),
            cache_path=Path(os.getenv("EDGEVIEWER_CACHE_PATH", "data/edge-cache.db")),
            cache_retention_days=int(os.getenv("EDGEVIEWER_CACHE_RETENTION_DAYS", "7")),
            log_path=Path(os.getenv("EDGEVIEWER_LOG_PATH", "logs/edge.log")),
        )

    @classmethod
    def from_yaml(cls, path: Path) -> "EdgeSettings":
        data = _load_yaml(path)
        return cls(
            server_url=str(data.get("server_url", cls.server_url)),
            edge_token=str(data.get("edge_token", cls.edge_token)),
            node_id=data.get("node_id"),
            node_name=data.get("node_name"),
            collection_interval_seconds=float(data.get("collection_interval_seconds", cls.collection_interval_seconds)),
            active_interval_seconds=float(data.get("active_interval_seconds", cls.active_interval_seconds)),
            keepalive_interval_seconds=float(data.get("keepalive_interval_seconds", cls.keepalive_interval_seconds)),
            cache_path=_path(data.get("cache_path", cls.cache_path)),
            cache_retention_days=int(data.get("cache_retention_days", cls.cache_retention_days)),
            log_path=_path(data.get("log_path", cls.log_path)),
        )
