from __future__ import annotations

import asyncio
import os
from pathlib import Path

import typer
import uvicorn

from edgeviewer.center import create_app
from edgeviewer.config import CenterSettings
from edgeviewer.edge import run_edge

app = typer.Typer(help="EdgeViewer center/edge GPU monitoring prototype.")


@app.command()
def center(
    host: str = typer.Option("0.0.0.0", help="Host for the center HTTP server."),
    port: int = typer.Option(8000, help="Port for the center HTTP server."),
    db_path: Path = typer.Option(Path("data/edgeviewer.db"), help="SQLite database path."),
    dashboard_token: str = typer.Option(os.getenv("DASHBOARD_TOKEN", "dev-dashboard-token"), help="Dashboard bearer token."),
    edge_token: str = typer.Option(os.getenv("EDGE_TOKEN", "dev-edge-token"), help="Edge registration token."),
    retention_days: int = typer.Option(7, help="Number of days to retain GPU snapshots."),
    offline_timeout_seconds: int = typer.Option(20, help="Seconds without heartbeat before a node is marked offline."),
    frontend_dist: Path = typer.Option(Path("frontend/dist"), help="Built frontend dist directory."),
) -> None:
    settings = CenterSettings(
        host=host,
        port=port,
        db_path=db_path,
        dashboard_token=dashboard_token,
        edge_token=edge_token,
        retention_days=retention_days,
        offline_timeout_seconds=offline_timeout_seconds,
        frontend_dist=frontend_dist,
    )
    uvicorn.run(create_app(settings), host=host, port=port)


@app.command()
def edge(
    server_url: str = typer.Option("ws://127.0.0.1:8000/ws/edge", help="Center edge WebSocket URL."),
    edge_token: str = typer.Option(os.getenv("EDGE_TOKEN", "dev-edge-token"), help="Edge token."),
    node_id: str | None = typer.Option(None, help="Stable node id. Defaults to ~/.edgeviewer/node_id."),
    node_name: str | None = typer.Option(None, help="Display name for this node."),
    interval_seconds: float = typer.Option(5.0, help="Heartbeat interval in seconds."),
) -> None:
    asyncio.run(
        run_edge(
            server_url=server_url,
            edge_token=edge_token,
            node_id=node_id,
            node_name=node_name,
            interval_seconds=interval_seconds,
        )
    )
