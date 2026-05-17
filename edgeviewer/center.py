from __future__ import annotations

import asyncio
import time
import uuid
from contextlib import asynccontextmanager, suppress
from datetime import datetime, timedelta
from pathlib import Path

from fastapi import Depends, FastAPI, Header, HTTPException, Query, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import ValidationError
from starlette import status

from edgeviewer.auth import reject_websocket, require_bearer_token, token_matches_query
from edgeviewer.config import CenterSettings
from edgeviewer.db import EdgeViewerDB
from edgeviewer.schemas import (
    CenterHistoryRequest,
    EdgeHeartbeatMessage,
    EdgeHistoryError,
    EdgeHistoryResponse,
    EdgeKeepaliveMessage,
    EdgeRegisterMessage,
    HistoryResponse,
    NodeEventsResponse,
    NodesResponse,
)


class DashboardConnections:
    def __init__(self, on_count_changed=None) -> None:
        self._connections: dict[WebSocket, float] = {}
        self._on_count_changed = on_count_changed

    async def connect(self, websocket: WebSocket) -> None:
        await websocket.accept()
        self._connections[websocket] = time.monotonic()
        await self._emit_count_changed()

    async def disconnect(self, websocket: WebSocket) -> None:
        old_count = self.count
        self._connections.pop(websocket, None)
        if self.count != old_count:
            await self._emit_count_changed()

    def mark_seen(self, websocket: WebSocket) -> None:
        if websocket in self._connections:
            self._connections[websocket] = time.monotonic()

    @property
    def count(self) -> int:
        return len(self._connections)

    async def _emit_count_changed(self) -> None:
        if self._on_count_changed is not None:
            await self._on_count_changed(self.count)

    async def broadcast(self, payload: dict) -> None:
        disconnected: list[WebSocket] = []
        for websocket in list(self._connections):
            try:
                await websocket.send_json(payload)
            except Exception:
                disconnected.append(websocket)
        for websocket in disconnected:
            await self.disconnect(websocket)

    async def prune_stale(self, stale_after_seconds: float) -> None:
        now = time.monotonic()
        stale = [
            websocket
            for websocket, last_seen in list(self._connections.items())
            if now - last_seen > stale_after_seconds
        ]
        for websocket in stale:
            with suppress(Exception):
                await websocket.close()
            await self.disconnect(websocket)


class EdgeConnections:
    def __init__(self) -> None:
        self._by_node: dict[str, WebSocket] = {}
        self._send_locks: dict[str, asyncio.Lock] = {}
        self._history_pending: dict[str, asyncio.Future[dict]] = {}

    def set(self, node_id: str, websocket: WebSocket) -> None:
        self._by_node[node_id] = websocket
        self._send_locks.setdefault(node_id, asyncio.Lock())

    def is_current(self, node_id: str, websocket: WebSocket) -> bool:
        return self._by_node.get(node_id) is websocket

    def discard(self, node_id: str, websocket: WebSocket) -> None:
        if self.is_current(node_id, websocket):
            self._by_node.pop(node_id, None)

    async def send(self, node_id: str, payload: dict) -> bool:
        websocket = self._by_node.get(node_id)
        if websocket is None:
            return False
        lock = self._send_locks.setdefault(node_id, asyncio.Lock())
        async with lock:
            await websocket.send_json(payload)
        return True

    async def broadcast(self, payload: dict) -> None:
        for node_id in list(self._by_node):
            with suppress(Exception):
                await self.send(node_id, payload)

    async def set_mode_for_all(self, active: bool) -> None:
        await self.broadcast({"type": "set_mode", "mode": "active" if active else "idle"})

    async def request_history(self, request: CenterHistoryRequest, timeout_seconds: float = 30.0) -> dict:
        future: asyncio.Future[dict] = asyncio.get_running_loop().create_future()
        self._history_pending[request.request_id] = future
        try:
            sent = await self.send(request.node_id, request.model_dump(mode="json"))
            if not sent:
                raise HTTPException(status_code=409, detail="Edge is not connected")
            return await asyncio.wait_for(future, timeout=timeout_seconds)
        except asyncio.TimeoutError as exc:
            raise HTTPException(status_code=504, detail="Timed out waiting for edge history") from exc
        finally:
            self._history_pending.pop(request.request_id, None)

    def resolve_history_response(self, response: EdgeHistoryResponse) -> None:
        future = self._history_pending.get(response.request_id)
        if future is not None and not future.done():
            future.set_result(response.model_dump(mode="json"))

    def resolve_history_error(self, response: EdgeHistoryError) -> None:
        future = self._history_pending.get(response.request_id)
        if future is not None and not future.done():
            future.set_exception(HTTPException(status_code=502, detail=response.message))


def create_app(settings: CenterSettings | None = None) -> FastAPI:
    settings = settings or CenterSettings.from_env()
    db = EdgeViewerDB(settings.db_path)
    edges = EdgeConnections()

    async def dashboard_count_changed(count: int) -> None:
        await edges.set_mode_for_all(active=count > 0)
        await db.record_event(None, "dashboard_activity", f"{count} 个活跃看板窗口")

    dashboards = DashboardConnections(on_count_changed=dashboard_count_changed)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        await db.init()
        await db.cleanup_old_snapshots(settings.retention_days)
        app.state.background_tasks = [
            asyncio.create_task(_offline_monitor(db, dashboards, settings.offline_timeout_seconds)),
            asyncio.create_task(_dashboard_monitor(dashboards)),
            asyncio.create_task(_retention_monitor(db, settings.retention_days)),
        ]
        try:
            yield
        finally:
            for task in app.state.background_tasks:
                task.cancel()
            for task in app.state.background_tasks:
                with suppress(asyncio.CancelledError):
                    await task

    app = FastAPI(title="EdgeViewer Center", version="0.1.0", lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.state.db = db
    app.state.settings = settings
    app.state.dashboards = dashboards
    app.state.edges = edges
    app.state.background_tasks = []

    def dashboard_auth(authorization: str | None = Header(default=None)) -> None:
        require_bearer_token(settings.dashboard_token, authorization)

    @app.get("/api/health")
    async def health() -> dict:
        return {"ok": True}

    @app.get("/api/nodes", response_model=NodesResponse, dependencies=[Depends(dashboard_auth)])
    async def get_nodes() -> dict:
        return {"nodes": await db.get_nodes()}

    @app.get("/api/nodes/{node_id}", dependencies=[Depends(dashboard_auth)])
    async def get_node(node_id: str) -> dict:
        node = await db.get_node(node_id)
        if node is None:
            raise HTTPException(status_code=404, detail="Node not found")
        return node

    @app.get("/api/events", response_model=NodeEventsResponse, dependencies=[Depends(dashboard_auth)])
    async def get_events(
        node_id: str | None = Query(default=None),
        limit: int = Query(default=200, ge=1, le=1000),
    ) -> dict:
        return {"events": await db.get_events(node_id=node_id, limit=limit)}

    @app.get("/api/nodes/{node_id}/history", response_model=HistoryResponse, dependencies=[Depends(dashboard_auth)])
    async def get_node_history(
        node_id: str,
        granularity: str = Query(default="1min", pattern="^(1min|10min|30min|1h|full)$"),
        since: datetime | None = Query(default=None),
        until: datetime | None = Query(default=None),
        limit: int = Query(default=1000, ge=1, le=20000),
    ) -> dict:
        if await db.get_node(node_id) is None:
            raise HTTPException(status_code=404, detail="Node not found")
        request = CenterHistoryRequest(
            type="history_request",
            request_id=uuid.uuid4().hex,
            node_id=node_id,
            granularity=granularity,
            since=since,
            until=until,
            limit=200000 if granularity == "full" else limit,
        )
        response = await edges.request_history(request)
        return {
            "node_id": node_id,
            "granularity": response["granularity"],
            "snapshots": response["snapshots"],
        }

    @app.websocket("/ws/dashboard")
    async def dashboard_ws(websocket: WebSocket, token: str | None = Query(default=None)) -> None:
        if not token_matches_query(token, settings.dashboard_token):
            await reject_websocket(websocket)
            return
        await dashboards.connect(websocket)
        try:
            await websocket.send_json({"type": "snapshot", "nodes": await db.get_nodes()})
            while True:
                await websocket.receive_text()
                dashboards.mark_seen(websocket)
        except WebSocketDisconnect:
            await dashboards.disconnect(websocket)
        except Exception:
            await dashboards.disconnect(websocket)

    @app.websocket("/ws/edge")
    async def edge_ws(websocket: WebSocket, token: str | None = Query(default=None)) -> None:
        if not token_matches_query(token, settings.edge_token):
            await reject_websocket(websocket)
            return
        await websocket.accept()
        node_id: str | None = None
        try:
            raw = await websocket.receive_json()
            register = EdgeRegisterMessage.model_validate(raw)
            node = register.node
            node_id = node.node_id
            edges.set(node_id, websocket)
            await db.upsert_node_registration(node)
            await db.record_event(node_id, "edge_connected", f"{node.node_name} 已连接")
            await dashboards.broadcast({"type": "node_update", "node": await db.get_node(node_id)})
            await edges.send(node_id, {"type": "set_mode", "mode": "active" if dashboards.count > 0 else "idle"})

            while True:
                raw = await websocket.receive_json()
                message_type = raw.get("type")
                if message_type == "heartbeat":
                    heartbeat = EdgeHeartbeatMessage.model_validate(raw)
                    if heartbeat.node_id != node_id:
                        await db.record_event(node_id, "edge_error", "Heartbeat node_id mismatch")
                        await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
                        return
                    await db.ingest_heartbeat(heartbeat)
                    await dashboards.broadcast({"type": "node_update", "node": await db.get_node(node_id)})
                    continue
                if message_type == "keepalive":
                    keepalive = EdgeKeepaliveMessage.model_validate(raw)
                    if keepalive.node_id != node_id:
                        await db.record_event(node_id, "edge_error", "Keepalive node_id mismatch")
                        await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
                        return
                    await db.ingest_keepalive(keepalive)
                    await dashboards.broadcast({"type": "node_update", "node": await db.get_node(node_id)})
                    continue
                if message_type == "history_response":
                    response = EdgeHistoryResponse.model_validate(raw)
                    edges.resolve_history_response(response)
                    continue
                if message_type == "history_error":
                    response = EdgeHistoryError.model_validate(raw)
                    edges.resolve_history_error(response)
                    continue
                else:
                    await db.record_event(node_id, "edge_error", f"Unknown edge message type: {message_type}")
                    await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
                    return
        except WebSocketDisconnect:
            pass
        except ValidationError as exc:
            await db.record_event(node_id, "edge_error", exc.json())
            with suppress(Exception):
                await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
        finally:
            if node_id is not None:
                was_current = edges.is_current(node_id, websocket)
                edges.discard(node_id, websocket)
                if was_current:
                    changed = await db.mark_node_offline(node_id)
                    if changed:
                        await db.record_event(node_id, "edge_disconnected", "edge WebSocket 已断开")
                        await dashboards.broadcast({"type": "node_update", "node": await db.get_node(node_id)})

    _mount_frontend(app, settings.frontend_dist)
    return app


async def _offline_monitor(db: EdgeViewerDB, dashboards: DashboardConnections, offline_timeout_seconds: int) -> None:
    timeout = timedelta(seconds=offline_timeout_seconds)
    while True:
        await asyncio.sleep(5)
        offline_nodes = await db.mark_stale_nodes_offline(timeout)
        for node_id in offline_nodes:
            await db.record_event(node_id, "edge_timeout", "节点心跳超时")
            await dashboards.broadcast({"type": "node_update", "node": await db.get_node(node_id)})


async def _dashboard_monitor(dashboards: DashboardConnections) -> None:
    while True:
        await asyncio.sleep(10)
        await dashboards.prune_stale(stale_after_seconds=35)


async def _retention_monitor(db: EdgeViewerDB, retention_days: int) -> None:
    while True:
        await asyncio.sleep(60 * 60)
        await db.cleanup_old_snapshots(retention_days)


def _mount_frontend(app: FastAPI, frontend_dist: Path) -> None:
    index_html = frontend_dist / "index.html"
    assets_dir = frontend_dist / "assets"
    if assets_dir.exists():
        app.mount("/assets", StaticFiles(directory=assets_dir), name="assets")
    if index_html.exists():
        @app.get("/{path:path}", include_in_schema=False)
        async def spa_fallback(path: str) -> FileResponse:
            return FileResponse(index_html)
