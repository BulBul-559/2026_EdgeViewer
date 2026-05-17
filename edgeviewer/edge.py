from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import socket
import time
import uuid
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

import websockets

from edgeviewer import __version__
from edgeviewer.edge_cache import EdgeHistoryCache
from edgeviewer.logging_config import setup_edge_logging
from edgeviewer.nvml_collector import NvmlCollector
from edgeviewer.schemas import (
    CenterHistoryRequest,
    EdgeHeartbeatMessage,
    EdgeHistoryError,
    EdgeHistoryResponse,
    EdgeKeepaliveMessage,
    EdgeRegisterMessage,
    GpuStatus,
    NodeRegistration,
)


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
    collection_interval_seconds: float = 5.0,
    active_interval_seconds: float = 5.0,
    keepalive_interval_seconds: float = 30.0,
    cache_path: Path = Path("data/edge-cache.db"),
    cache_retention_days: int = 7,
    log_path: Path = Path("logs/edge.log"),
) -> None:
    node_id = node_id or default_node_id()
    node_name = node_name or socket.gethostname()
    hostname = socket.gethostname()
    logger = setup_edge_logging(log_path)
    collector = NvmlCollector()
    cache = EdgeHistoryCache(cache_path)
    await cache.init()
    await cache.cleanup(cache_retention_days)
    reconnect_delay = 1.0
    try:
        while True:
            url = with_token(server_url, edge_token)
            try:
                async with websockets.connect(url, ping_interval=20, ping_timeout=20) as websocket:
                    logger.info("connected to center %s", server_url)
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
                    await _run_connected(
                        websocket=websocket,
                        logger=logger,
                        collector=collector,
                        cache=cache,
                        node_id=node_id,
                        collection_interval_seconds=collection_interval_seconds,
                        active_interval_seconds=active_interval_seconds,
                        keepalive_interval_seconds=keepalive_interval_seconds,
                        cache_retention_days=cache_retention_days,
                    )
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                logger.warning("edge connection failed: %s; reconnecting in %.0fs", exc, reconnect_delay)
                await asyncio.sleep(reconnect_delay)
                reconnect_delay = min(reconnect_delay * 2, 30.0)
    finally:
        collector.shutdown()


async def _run_connected(
    websocket,
    logger: logging.Logger,
    collector: NvmlCollector,
    cache: EdgeHistoryCache,
    node_id: str,
    collection_interval_seconds: float,
    active_interval_seconds: float,
    keepalive_interval_seconds: float,
    cache_retention_days: int,
) -> None:
    send_lock = asyncio.Lock()
    latest_lock = asyncio.Lock()
    mode_changed = asyncio.Event()
    state = {
        "mode": "idle",
        "latest_gpus": [],
        "latest_gpu_count": 0,
    }

    async def send_json(payload: str) -> None:
        async with send_lock:
            await websocket.send(payload)

    async def collect_loop() -> None:
        next_cleanup = time.monotonic() + 3600
        while True:
            captured_at = datetime.now(UTC)
            try:
                gpus = collector.collect()
                await cache.add_samples(node_id=node_id, gpus=gpus, captured_at=captured_at)
                async with latest_lock:
                    state["latest_gpus"] = gpus
                    state["latest_gpu_count"] = len(gpus)
            except Exception:
                logger.exception("failed to collect GPU status")
            if time.monotonic() >= next_cleanup:
                deleted = await cache.cleanup(cache_retention_days)
                if deleted:
                    logger.info("cleaned %s old edge history samples", deleted)
                next_cleanup = time.monotonic() + 3600
            await asyncio.sleep(collection_interval_seconds)

    async def report_loop() -> None:
        current_mode: str | None = None
        last_sent = 0.0
        while True:
            mode = str(state["mode"])
            if mode != current_mode:
                current_mode = mode
                last_sent = 0.0
            interval = active_interval_seconds if mode == "active" else keepalive_interval_seconds
            elapsed = time.monotonic() - last_sent
            if elapsed >= interval:
                async with latest_lock:
                    gpus: list[GpuStatus] = list(state["latest_gpus"])
                    gpu_count = int(state["latest_gpu_count"])
                if mode == "active":
                    message = EdgeHeartbeatMessage(
                        type="heartbeat",
                        node_id=node_id,
                        node_time=datetime.now(UTC),
                        gpu_count=len(gpus),
                        gpus=gpus,
                    )
                    await send_json(message.model_dump_json())
                else:
                    message = EdgeKeepaliveMessage(
                        type="keepalive",
                        node_id=node_id,
                        node_time=datetime.now(UTC),
                        gpu_count=gpu_count,
                    )
                    await send_json(message.model_dump_json())
                last_sent = time.monotonic()
                continue
            wait_for = max(0.1, interval - elapsed)
            try:
                await asyncio.wait_for(mode_changed.wait(), timeout=wait_for)
                mode_changed.clear()
            except asyncio.TimeoutError:
                pass

    async def receive_loop() -> None:
        async for message in websocket:
            raw = json.loads(message)
            message_type = raw.get("type")
            if message_type == "set_mode":
                mode = raw.get("mode")
                if mode in {"active", "idle"} and mode != state["mode"]:
                    state["mode"] = mode
                    mode_changed.set()
                    logger.info("switched report mode to %s", mode)
                continue
            if message_type == "history_request":
                request = CenterHistoryRequest.model_validate(raw)
                logger.info("history request %s granularity=%s", request.request_id, request.granularity)
                try:
                    snapshots = await cache.get_history(
                        node_id=node_id,
                        granularity=request.granularity,
                        since=request.since,
                        until=request.until,
                        limit=request.limit,
                    )
                    response = EdgeHistoryResponse(
                        type="history_response",
                        request_id=request.request_id,
                        node_id=node_id,
                        granularity=request.granularity,
                        snapshots=snapshots,
                    )
                    await send_json(response.model_dump_json())
                except Exception as exc:
                    logger.exception("failed to serve history request")
                    response = EdgeHistoryError(
                        type="history_error",
                        request_id=raw.get("request_id", ""),
                        node_id=node_id,
                        message=str(exc),
                    )
                    await send_json(response.model_dump_json())
                continue
            logger.warning("unknown center message: %s", raw)

    tasks = [
        asyncio.create_task(collect_loop()),
        asyncio.create_task(report_loop()),
        asyncio.create_task(receive_loop()),
    ]
    done, pending = await asyncio.wait(tasks, return_when=asyncio.FIRST_EXCEPTION)
    for task in pending:
        task.cancel()
    for task in pending:
        with contextlib.suppress(asyncio.CancelledError):
            await task
    for task in done:
        task.result()
