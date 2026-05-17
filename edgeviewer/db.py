from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import aiosqlite

from edgeviewer.schemas import EdgeHeartbeatMessage, EdgeKeepaliveMessage, NodeRegistration


def utc_now() -> datetime:
    return datetime.now(UTC)


def parse_dt(value: str | None) -> datetime | None:
    if not value:
        return None
    return datetime.fromisoformat(value)


class EdgeViewerDB:
    def __init__(self, path: Path) -> None:
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)

    async def init(self) -> None:
        async with aiosqlite.connect(self.path) as db:
            await db.execute("PRAGMA journal_mode=WAL")
            await db.execute("PRAGMA foreign_keys=ON")
            await db.executescript(
                """
                CREATE TABLE IF NOT EXISTS nodes (
                    node_id TEXT PRIMARY KEY,
                    node_name TEXT NOT NULL,
                    hostname TEXT NOT NULL,
                    agent_version TEXT NOT NULL,
                    first_seen TEXT NOT NULL,
                    last_seen TEXT,
                    online INTEGER NOT NULL DEFAULT 0,
                    gpu_count INTEGER NOT NULL DEFAULT 0
                );

                CREATE TABLE IF NOT EXISTS gpu_latest (
                    node_id TEXT NOT NULL,
                    gpu_uuid TEXT NOT NULL,
                    gpu_index INTEGER NOT NULL,
                    name TEXT NOT NULL,
                    utilization_gpu_percent INTEGER,
                    memory_used_mb INTEGER NOT NULL,
                    memory_total_mb INTEGER NOT NULL,
                    temperature_c INTEGER,
                    power_w REAL,
                    running_process_count INTEGER NOT NULL,
                    compute_process_count INTEGER NOT NULL DEFAULT 0,
                    graphics_process_count INTEGER NOT NULL DEFAULT 0,
                    process_summaries_json TEXT NOT NULL DEFAULT '[]',
                    updated_at TEXT NOT NULL,
                    PRIMARY KEY (node_id, gpu_uuid),
                    FOREIGN KEY (node_id) REFERENCES nodes(node_id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS gpu_snapshots (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    node_id TEXT NOT NULL,
                    gpu_uuid TEXT NOT NULL,
                    gpu_index INTEGER NOT NULL,
                    name TEXT NOT NULL,
                    utilization_gpu_percent INTEGER,
                    memory_used_mb INTEGER NOT NULL,
                    memory_total_mb INTEGER NOT NULL,
                    temperature_c INTEGER,
                    power_w REAL,
                    running_process_count INTEGER NOT NULL,
                    compute_process_count INTEGER NOT NULL DEFAULT 0,
                    graphics_process_count INTEGER NOT NULL DEFAULT 0,
                    process_summaries_json TEXT NOT NULL DEFAULT '[]',
                    captured_at TEXT NOT NULL,
                    FOREIGN KEY (node_id) REFERENCES nodes(node_id) ON DELETE CASCADE
                );

                CREATE INDEX IF NOT EXISTS idx_gpu_snapshots_node_time
                    ON gpu_snapshots(node_id, captured_at DESC);
                CREATE INDEX IF NOT EXISTS idx_gpu_snapshots_captured_at
                    ON gpu_snapshots(captured_at);

                CREATE TABLE IF NOT EXISTS node_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    node_id TEXT,
                    event_type TEXT NOT NULL,
                    message TEXT,
                    created_at TEXT NOT NULL
                );
                """
            )
            await self._ensure_column(db, "gpu_latest", "compute_process_count", "INTEGER NOT NULL DEFAULT 0")
            await self._ensure_column(db, "gpu_latest", "graphics_process_count", "INTEGER NOT NULL DEFAULT 0")
            await self._ensure_column(db, "gpu_latest", "process_summaries_json", "TEXT NOT NULL DEFAULT '[]'")
            await self._ensure_column(db, "gpu_snapshots", "compute_process_count", "INTEGER NOT NULL DEFAULT 0")
            await self._ensure_column(db, "gpu_snapshots", "graphics_process_count", "INTEGER NOT NULL DEFAULT 0")
            await self._ensure_column(db, "gpu_snapshots", "process_summaries_json", "TEXT NOT NULL DEFAULT '[]'")
            await db.commit()

    @staticmethod
    async def _ensure_column(db: aiosqlite.Connection, table: str, column: str, definition: str) -> None:
        cursor = await db.execute(f"PRAGMA table_info({table})")
        columns = {row[1] for row in await cursor.fetchall()}
        if column not in columns:
            await db.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")

    async def record_event(self, node_id: str | None, event_type: str, message: str | None = None) -> None:
        async with aiosqlite.connect(self.path) as db:
            await db.execute(
                "INSERT INTO node_events (node_id, event_type, message, created_at) VALUES (?, ?, ?, ?)",
                (node_id, event_type, message, utc_now().isoformat()),
            )
            await db.commit()

    async def upsert_node_registration(self, node: NodeRegistration) -> None:
        now = utc_now().isoformat()
        async with aiosqlite.connect(self.path) as db:
            await db.execute(
                """
                INSERT INTO nodes (node_id, node_name, hostname, agent_version, first_seen, last_seen, online, gpu_count)
                VALUES (?, ?, ?, ?, ?, ?, 1, 0)
                ON CONFLICT(node_id) DO UPDATE SET
                    node_name = excluded.node_name,
                    hostname = excluded.hostname,
                    agent_version = excluded.agent_version,
                    last_seen = excluded.last_seen,
                    online = 1
                """,
                (node.node_id, node.node_name, node.hostname, node.agent_version, now, now),
            )
            await db.commit()

    async def ingest_heartbeat(self, heartbeat: EdgeHeartbeatMessage) -> None:
        now = utc_now().isoformat()
        async with aiosqlite.connect(self.path) as db:
            await db.execute(
                "UPDATE nodes SET last_seen = ?, online = 1, gpu_count = ? WHERE node_id = ?",
                (now, heartbeat.gpu_count, heartbeat.node_id),
            )
            for gpu in heartbeat.gpus:
                await db.execute(
                    """
                    INSERT INTO gpu_latest (
                        node_id, gpu_uuid, gpu_index, name, utilization_gpu_percent,
                        memory_used_mb, memory_total_mb, temperature_c, power_w,
                        running_process_count, compute_process_count, graphics_process_count,
                        process_summaries_json, updated_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(node_id, gpu_uuid) DO UPDATE SET
                        gpu_index = excluded.gpu_index,
                        name = excluded.name,
                        utilization_gpu_percent = excluded.utilization_gpu_percent,
                        memory_used_mb = excluded.memory_used_mb,
                        memory_total_mb = excluded.memory_total_mb,
                        temperature_c = excluded.temperature_c,
                        power_w = excluded.power_w,
                        running_process_count = excluded.running_process_count,
                        compute_process_count = excluded.compute_process_count,
                        graphics_process_count = excluded.graphics_process_count,
                        process_summaries_json = excluded.process_summaries_json,
                        updated_at = excluded.updated_at
                    """,
                    (
                        heartbeat.node_id,
                        gpu.uuid,
                        gpu.index,
                        gpu.name,
                        gpu.utilization_gpu_percent,
                        gpu.memory_used_mb,
                        gpu.memory_total_mb,
                        gpu.temperature_c,
                        gpu.power_w,
                        gpu.running_process_count,
                        gpu.compute_process_count,
                        gpu.graphics_process_count,
                        dumps([process.model_dump() for process in gpu.processes]),
                        now,
                    ),
                )
                await db.execute(
                    """
                    INSERT INTO gpu_snapshots (
                        node_id, gpu_uuid, gpu_index, name, utilization_gpu_percent,
                        memory_used_mb, memory_total_mb, temperature_c, power_w,
                        running_process_count, compute_process_count, graphics_process_count,
                        process_summaries_json, captured_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        heartbeat.node_id,
                        gpu.uuid,
                        gpu.index,
                        gpu.name,
                        gpu.utilization_gpu_percent,
                        gpu.memory_used_mb,
                        gpu.memory_total_mb,
                        gpu.temperature_c,
                        gpu.power_w,
                        gpu.running_process_count,
                        gpu.compute_process_count,
                        gpu.graphics_process_count,
                        dumps([process.model_dump() for process in gpu.processes]),
                        now,
                    ),
                )
            await db.commit()

    async def ingest_keepalive(self, keepalive: EdgeKeepaliveMessage) -> None:
        async with aiosqlite.connect(self.path) as db:
            await db.execute(
                "UPDATE nodes SET last_seen = ?, online = 1, gpu_count = ? WHERE node_id = ?",
                (utc_now().isoformat(), keepalive.gpu_count, keepalive.node_id),
            )
            await db.commit()

    async def mark_node_offline(self, node_id: str) -> bool:
        async with aiosqlite.connect(self.path) as db:
            cursor = await db.execute("SELECT online FROM nodes WHERE node_id = ?", (node_id,))
            row = await cursor.fetchone()
            if not row or row[0] == 0:
                return False
            await db.execute("UPDATE nodes SET online = 0 WHERE node_id = ?", (node_id,))
            await db.commit()
            return True

    async def mark_stale_nodes_offline(self, offline_after: timedelta) -> list[str]:
        cutoff = (utc_now() - offline_after).isoformat()
        async with aiosqlite.connect(self.path) as db:
            cursor = await db.execute(
                "SELECT node_id FROM nodes WHERE online = 1 AND (last_seen IS NULL OR last_seen < ?)",
                (cutoff,),
            )
            node_ids = [row[0] for row in await cursor.fetchall()]
            if node_ids:
                await db.executemany("UPDATE nodes SET online = 0 WHERE node_id = ?", [(node_id,) for node_id in node_ids])
                await db.commit()
            return node_ids

    async def cleanup_old_snapshots(self, retention_days: int) -> int:
        cutoff = (utc_now() - timedelta(days=retention_days)).isoformat()
        async with aiosqlite.connect(self.path) as db:
            cursor = await db.execute("DELETE FROM gpu_snapshots WHERE captured_at < ?", (cutoff,))
            await db.commit()
            return cursor.rowcount

    async def get_nodes(self) -> list[dict]:
        async with aiosqlite.connect(self.path) as db:
            db.row_factory = aiosqlite.Row
            nodes_cursor = await db.execute("SELECT * FROM nodes ORDER BY online DESC, node_name ASC")
            node_rows = await nodes_cursor.fetchall()
            gpu_cursor = await db.execute("SELECT * FROM gpu_latest ORDER BY node_id ASC, gpu_index ASC")
            gpu_rows = await gpu_cursor.fetchall()

        gpus_by_node: dict[str, list[dict]] = {}
        for row in gpu_rows:
            gpus_by_node.setdefault(row["node_id"], []).append(self._gpu_row_to_dict(row, "updated_at"))

        nodes = []
        for row in node_rows:
            nodes.append(
                {
                    "node_id": row["node_id"],
                    "node_name": row["node_name"],
                    "hostname": row["hostname"],
                    "agent_version": row["agent_version"],
                    "first_seen": row["first_seen"],
                    "last_seen": row["last_seen"],
                    "online": bool(row["online"]),
                    "gpu_count": row["gpu_count"],
                    "gpus": gpus_by_node.get(row["node_id"], []),
                }
            )
        return nodes

    async def get_node(self, node_id: str) -> dict | None:
        nodes = await self.get_nodes()
        return next((node for node in nodes if node["node_id"] == node_id), None)

    async def get_history(self, node_id: str, since: datetime | None, limit: int) -> list[dict]:
        params: list[object] = [node_id]
        where = "node_id = ?"
        if since is not None:
            where += " AND captured_at >= ?"
            params.append(since.isoformat())
        params.append(limit)
        async with aiosqlite.connect(self.path) as db:
            db.row_factory = aiosqlite.Row
            cursor = await db.execute(
                f"""
                SELECT * FROM gpu_snapshots
                WHERE {where}
                ORDER BY captured_at DESC, gpu_index ASC
                LIMIT ?
                """,
                params,
            )
            rows = await cursor.fetchall()
        return [self._gpu_row_to_dict(row, "captured_at") for row in rows]

    async def get_events(self, node_id: str | None = None, limit: int = 200) -> list[dict]:
        params: list[object] = []
        where = ""
        if node_id:
            where = "WHERE node_id = ?"
            params.append(node_id)
        params.append(limit)
        async with aiosqlite.connect(self.path) as db:
            db.row_factory = aiosqlite.Row
            cursor = await db.execute(
                f"""
                SELECT id, node_id, event_type, message, created_at
                FROM node_events
                {where}
                ORDER BY id DESC
                LIMIT ?
                """,
                params,
            )
            rows = await cursor.fetchall()
        return [
            {
                "id": row["id"],
                "node_id": row["node_id"],
                "event_type": row["event_type"],
                "message": row["message"],
                "created_at": row["created_at"],
            }
            for row in rows
        ]

    @staticmethod
    def _gpu_row_to_dict(row: aiosqlite.Row, timestamp_key: str) -> dict:
        return {
            "index": row["gpu_index"],
            "uuid": row["gpu_uuid"],
            "name": row["name"],
            "utilization_gpu_percent": row["utilization_gpu_percent"],
            "memory_used_mb": row["memory_used_mb"],
            "memory_total_mb": row["memory_total_mb"],
            "temperature_c": row["temperature_c"],
            "power_w": row["power_w"],
            "running_process_count": row["running_process_count"],
            "compute_process_count": row["compute_process_count"],
            "graphics_process_count": row["graphics_process_count"],
            "processes": json.loads(row["process_summaries_json"] or "[]"),
            "updated_at": row[timestamp_key],
        }


def dumps(data: object) -> str:
    return json.dumps(data, ensure_ascii=False, separators=(",", ":"))
