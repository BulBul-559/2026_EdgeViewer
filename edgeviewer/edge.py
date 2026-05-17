from __future__ import annotations

import asyncio
import socket
import uuid
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

import websockets

from edgeviewer import __version__
from edgeviewer.nvml_collector import NvmlCollector
from edgeviewer.schemas import EdgeHeartbeatMessage, EdgeRegisterMessage, NodeRegistration


def default_node_id(path: Path | None = None) -> str:
    path = path or Path.home() / ".edgeviewer" / "node_id"
    if path.exists():
        return path.read_text(encoding="utf-8").strip()
    path.parent.mkdir(parents=True, exist_ok=True)
    node_id = f"node-{uuid.uuid4().hex}"
    path.write_text(node_id, encoding="utf-8")
    return node_id


def with_token(url: str, token: str) -> str:
    parsed = urlparse(url)
    query = dict(parse_qsl(parsed.query, keep_blank_values=True))
    query["token"] = token
    return urlunparse(parsed._replace(query=urlencode(query)))


async def run_edge(
    server_url: str,
    edge_token: str,
    node_id: str | None = None,
    node_name: str | None = None,
    interval_seconds: float = 5.0,
) -> None:
    node_id = node_id or default_node_id()
    node_name = node_name or socket.gethostname()
    hostname = socket.gethostname()
    collector = NvmlCollector()
    reconnect_delay = 1.0
    try:
        while True:
            url = with_token(server_url, edge_token)
            try:
                async with websockets.connect(url, ping_interval=20, ping_timeout=20) as websocket:
                    reconnect_delay = 1.0
                    registration = EdgeRegisterMessage(
                        type="register",
                        node=NodeRegistration(
                            node_id=node_id,
                            node_name=node_name,
                            hostname=hostname,
                            agent_version=__version__,
                        ),
                    )
                    await websocket.send(registration.model_dump_json())
                    while True:
                        gpus = collector.collect()
                        heartbeat = EdgeHeartbeatMessage(
                            type="heartbeat",
                            node_id=node_id,
                            node_time=datetime.now(UTC),
                            gpu_count=len(gpus),
                            gpus=gpus,
                        )
                        await websocket.send(heartbeat.model_dump_json())
                        await asyncio.sleep(interval_seconds)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                print(f"edge connection failed: {exc}; reconnecting in {reconnect_delay:.0f}s", flush=True)
                await asyncio.sleep(reconnect_delay)
                reconnect_delay = min(reconnect_delay * 2, 30.0)
    finally:
        collector.shutdown()
