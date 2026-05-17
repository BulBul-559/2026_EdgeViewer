from __future__ import annotations

import asyncio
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
from edgeviewer.schemas import EdgeHeartbeatMessage, EdgeRegisterMessage, HistoryResponse, NodesResponse


class DashboardConnections:
    def __init__(self) -> None:
        self._connections: set[WebSocket] = set()

    async def connect(self, websocket: WebSocket) -> None:
        await websocket.accept()
        self._connections.add(websocket)

    def disconnect(self, websocket: WebSocket) -> None:
        self._connections.discard(websocket)

    async def broadcast(self, payload: dict) -> None:
        disconnected: list[WebSocket] = []
        for websocket in list(self._connections):
            try:
                await websocket.send_json(payload)
            except Exception:
                disconnected.append(websocket)
        for websocket in disconnected:
            self.disconnect(websocket)


class EdgeConnections:
    def __init__(self) -> None:
        self._by_node: dict[str, WebSocket] = {}

    def set(self, node_id: str, websocket: WebSocket) -> None:
        self._by_node[node_id] = websocket

    def is_current(self, node_id: str, websocket: WebSocket) -> bool:
        return self._by_node.get(node_id) is websocket

    def discard(self, node_id: str, websocket: WebSocket) -> None:
        if self.is_current(node_id, websocket):
            self._by_node.pop(node_id, None)


def create_app(settings: CenterSettings | None = None) -> FastAPI:
    settings = settings or CenterSettings.from_env()
    db = EdgeViewerDB(settings.db_path)
    dashboards = DashboardConnections()
    edges = EdgeConnections()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        await db.init()
        await db.cleanup_old_snapshots(settings.retention_days)
        app.state.background_tasks = [
            asyncio.create_task(_offline_monitor(db, dashboards, settings.offline_timeout_seconds)),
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

    @app.get("/api/nodes/{node_id}/history", response_model=HistoryResponse, dependencies=[Depends(dashboard_auth)])
    async def get_node_history(
        node_id: str,
        since: datetime | None = Query(default=None),
        limit: int = Query(default=1000, ge=1, le=20000),
    ) -> dict:
        if await db.get_node(node_id) is None:
            raise HTTPException(status_code=404, detail="Node not found")
        return {"node_id": node_id, "snapshots": await db.get_history(node_id, since, limit)}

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
        except WebSocketDisconnect:
            dashboards.disconnect(websocket)
        except Exception:
            dashboards.disconnect(websocket)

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
            await db.record_event(node_id, "edge_connected", f"{node.node_name} connected")
            await dashboards.broadcast({"type": "node_update", "node": await db.get_node(node_id)})

            while True:
                raw = await websocket.receive_json()
                heartbeat = EdgeHeartbeatMessage.model_validate(raw)
                if heartbeat.node_id != node_id:
                    await db.record_event(node_id, "edge_error", "Heartbeat node_id mismatch")
                    await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
                    return
                await db.ingest_heartbeat(heartbeat)
                await dashboards.broadcast({"type": "node_update", "node": await db.get_node(node_id)})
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
                        await db.record_event(node_id, "edge_disconnected", "Edge websocket disconnected")
                        await dashboards.broadcast({"type": "node_update", "node": await db.get_node(node_id)})

    _mount_frontend(app, settings.frontend_dist)
    return app


async def _offline_monitor(db: EdgeViewerDB, dashboards: DashboardConnections, offline_timeout_seconds: int) -> None:
    timeout = timedelta(seconds=offline_timeout_seconds)
    while True:
        await asyncio.sleep(5)
        offline_nodes = await db.mark_stale_nodes_offline(timeout)
        for node_id in offline_nodes:
            await db.record_event(node_id, "edge_timeout", "Node heartbeat timed out")
            await dashboards.broadcast({"type": "node_update", "node": await db.get_node(node_id)})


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
