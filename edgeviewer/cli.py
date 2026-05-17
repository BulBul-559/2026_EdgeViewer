from __future__ import annotations

import asyncio
import os
from dataclasses import replace
from pathlib import Path

import typer
import uvicorn

from edgeviewer.center import create_app
from edgeviewer.config import CenterSettings, EdgeSettings
from edgeviewer.edge import run_edge

app = typer.Typer(help="EdgeViewer center/edge GPU monitoring prototype.")


@app.command()
def center(
    config: Path | None = typer.Option(None, "--config", "-c", help="YAML config path."),
    host: str | None = typer.Option(None, help="Host for the center HTTP server."),
    port: int | None = typer.Option(None, help="Port for the center HTTP server."),
    db_path: Path | None = typer.Option(None, help="SQLite database path."),
    dashboard_token: str | None = typer.Option(os.getenv("DASHBOARD_TOKEN"), help="Dashboard bearer token."),
    edge_token: str | None = typer.Option(os.getenv("EDGE_TOKEN"), help="Edge registration token."),
    retention_days: int | None = typer.Option(None, help="Number of days to retain center snapshots."),
    offline_timeout_seconds: int | None = typer.Option(None, help="Seconds without heartbeat before a node is marked offline."),
    frontend_dist: Path | None = typer.Option(None, help="Built frontend dist directory."),
) -> None:
    settings = CenterSettings.from_yaml(config) if config else CenterSettings.from_env()
    settings = replace(
        settings,
        host=host if host is not None else settings.host,
        port=port if port is not None else settings.port,
        db_path=db_path if db_path is not None else settings.db_path,
        dashboard_token=dashboard_token if dashboard_token is not None else settings.dashboard_token,
        edge_token=edge_token if edge_token is not None else settings.edge_token,
        retention_days=retention_days if retention_days is not None else settings.retention_days,
        offline_timeout_seconds=offline_timeout_seconds if offline_timeout_seconds is not None else settings.offline_timeout_seconds,
        frontend_dist=frontend_dist if frontend_dist is not None else settings.frontend_dist,
    )
    uvicorn.run(create_app(settings), host=settings.host, port=settings.port)


@app.command()
def edge(
    config: Path | None = typer.Option(None, "--config", "-c", help="YAML config path."),
    server_url: str | None = typer.Option(None, help="Center edge WebSocket URL."),
    edge_token: str | None = typer.Option(os.getenv("EDGE_TOKEN"), help="Edge token."),
    node_id: str | None = typer.Option(None, help="Stable node id. Defaults to ~/.edgeviewer/node_id."),
    node_name: str | None = typer.Option(None, help="Display name for this node."),
    collection_interval_seconds: float | None = typer.Option(None, help="Local collection/cache interval in seconds."),
    active_interval_seconds: float | None = typer.Option(None, help="Detailed report interval in seconds."),
    keepalive_interval_seconds: float | None = typer.Option(None, help="Idle keepalive interval in seconds."),
    cache_path: Path | None = typer.Option(None, help="Local edge history cache path."),
    cache_retention_days: int | None = typer.Option(None, help="Local edge history retention days."),
    log_path: Path | None = typer.Option(None, help="Edge local log path."),
) -> None:
    settings = EdgeSettings.from_yaml(config) if config else EdgeSettings.from_env()
    settings = replace(
        settings,
        server_url=server_url if server_url is not None else settings.server_url,
        edge_token=edge_token if edge_token is not None else settings.edge_token,
        node_id=node_id if node_id is not None else settings.node_id,
        node_name=node_name if node_name is not None else settings.node_name,
        collection_interval_seconds=(
            collection_interval_seconds
            if collection_interval_seconds is not None
            else settings.collection_interval_seconds
        ),
        active_interval_seconds=active_interval_seconds if active_interval_seconds is not None else settings.active_interval_seconds,
        keepalive_interval_seconds=(
            keepalive_interval_seconds
            if keepalive_interval_seconds is not None
            else settings.keepalive_interval_seconds
        ),
        cache_path=cache_path if cache_path is not None else settings.cache_path,
        cache_retention_days=cache_retention_days if cache_retention_days is not None else settings.cache_retention_days,
        log_path=log_path if log_path is not None else settings.log_path,
    )
    asyncio.run(
        run_edge(
            server_url=settings.server_url,
            edge_token=settings.edge_token,
            node_id=settings.node_id,
            node_name=settings.node_name,
            collection_interval_seconds=settings.collection_interval_seconds,
            active_interval_seconds=settings.active_interval_seconds,
            keepalive_interval_seconds=settings.keepalive_interval_seconds,
            cache_path=settings.cache_path,
            cache_retention_days=settings.cache_retention_days,
            log_path=settings.log_path,
        )
    )
