from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

import aiosqlite

from edgeviewer.schemas import GpuSnapshot, GpuStatus


GRANULARITY_SECONDS = {
    "1min": 60,
    "10min": 600,
    "30min": 1800,
    "1h": 3600,
}


class EdgeHistoryCache:
    def __init__(self, path: Path) -> None:
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)

    async def init(self) -> None:
        async with aiosqlite.connect(self.path) as db:
            await db.execute("PRAGMA journal_mode=WAL")
            await db.executescript(
                """
                CREATE TABLE IF NOT EXISTS gpu_samples (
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
                    compute_process_count INTEGER NOT NULL,
                    graphics_process_count INTEGER NOT NULL,
                    process_summaries_json TEXT NOT NULL,
                    captured_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_gpu_samples_node_time
                    ON gpu_samples(node_id, captured_at);
                CREATE INDEX IF NOT EXISTS idx_gpu_samples_captured_at
                    ON gpu_samples(captured_at);
                """
            )
            await db.commit()

    async def add_samples(self, node_id: str, gpus: list[GpuStatus], captured_at: datetime) -> None:
        async with aiosqlite.connect(self.path) as db:
            await db.executemany(
                """
                INSERT INTO gpu_samples (
                    node_id, gpu_uuid, gpu_index, name, utilization_gpu_percent,
                    memory_used_mb, memory_total_mb, temperature_c, power_w,
                    running_process_count, compute_process_count, graphics_process_count,
                    process_summaries_json, captured_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    (
                        node_id,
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
                        json.dumps([process.model_dump() for process in gpu.processes], ensure_ascii=False, separators=(",", ":")),
                        captured_at.isoformat(),
                    )
                    for gpu in gpus
                ],
            )
            await db.commit()

    async def cleanup(self, retention_days: int) -> int:
        cutoff = (datetime.now(UTC) - timedelta(days=retention_days)).isoformat()
        async with aiosqlite.connect(self.path) as db:
            cursor = await db.execute("DELETE FROM gpu_samples WHERE captured_at < ?", (cutoff,))
            await db.commit()
            return cursor.rowcount

    async def get_history(
        self,
        node_id: str,
        granularity: str,
        since: datetime | None = None,
        until: datetime | None = None,
        limit: int = 200000,
    ) -> list[GpuSnapshot]:
        rows = await self._fetch_rows(node_id=node_id, since=since, until=until, limit=limit)
        if granularity == "full":
            return [row_to_snapshot(row) for row in rows]
        bucket_seconds = GRANULARITY_SECONDS[granularity]
        return aggregate_rows(rows, bucket_seconds)[-limit:]

    async def _fetch_rows(
        self,
        node_id: str,
        since: datetime | None,
        until: datetime | None,
        limit: int,
    ) -> list[aiosqlite.Row]:
        params: list[object] = [node_id]
        where = "node_id = ?"
        if since is not None:
            where += " AND captured_at >= ?"
            params.append(since.isoformat())
        if until is not None:
            where += " AND captured_at <= ?"
            params.append(until.isoformat())
        params.append(limit)
        async with aiosqlite.connect(self.path) as db:
            db.row_factory = aiosqlite.Row
            cursor = await db.execute(
                f"""
                SELECT *
                FROM gpu_samples
                WHERE {where}
                ORDER BY captured_at DESC
                LIMIT ?
                """,
                params,
            )
            rows = await cursor.fetchall()
        return list(reversed(rows))


@dataclass(slots=True)
class Bucket:
    gpu_uuid: str
    gpu_index: int
    name: str
    captured_at: datetime
    count: int = 0
    utilization_sum: int = 0
    utilization_count: int = 0
    memory_used_sum: int = 0
    memory_total_sum: int = 0
    temperature_sum: int = 0
    temperature_count: int = 0
    power_sum: float = 0.0
    power_count: int = 0
    running_process_count: int = 0
    compute_process_count: int = 0
    graphics_process_count: int = 0


def aggregate_rows(rows: list[aiosqlite.Row], bucket_seconds: int) -> list[GpuSnapshot]:
    buckets: dict[tuple[str, int], Bucket] = {}
    for row in rows:
        captured_at = datetime.fromisoformat(row["captured_at"])
        bucket_epoch = int(captured_at.timestamp()) // bucket_seconds * bucket_seconds
        bucket_at = datetime.fromtimestamp(bucket_epoch, tz=UTC)
        key = (row["gpu_uuid"], bucket_epoch)
        bucket = buckets.setdefault(
            key,
            Bucket(
                gpu_uuid=row["gpu_uuid"],
                gpu_index=row["gpu_index"],
                name=row["name"],
                captured_at=bucket_at,
            ),
        )
        bucket.count += 1
        if row["utilization_gpu_percent"] is not None:
            bucket.utilization_sum += row["utilization_gpu_percent"]
            bucket.utilization_count += 1
        bucket.memory_used_sum += row["memory_used_mb"]
        bucket.memory_total_sum += row["memory_total_mb"]
        if row["temperature_c"] is not None:
            bucket.temperature_sum += row["temperature_c"]
            bucket.temperature_count += 1
        if row["power_w"] is not None:
            bucket.power_sum += row["power_w"]
            bucket.power_count += 1
        bucket.running_process_count = max(bucket.running_process_count, row["running_process_count"])
        bucket.compute_process_count = max(bucket.compute_process_count, row["compute_process_count"])
        bucket.graphics_process_count = max(bucket.graphics_process_count, row["graphics_process_count"])

    snapshots = [
        GpuSnapshot(
            index=bucket.gpu_index,
            uuid=bucket.gpu_uuid,
            name=bucket.name,
            utilization_gpu_percent=avg_int(bucket.utilization_sum, bucket.utilization_count),
            memory_used_mb=avg_int(bucket.memory_used_sum, bucket.count) or 0,
            memory_total_mb=avg_int(bucket.memory_total_sum, bucket.count) or 0,
            temperature_c=avg_int(bucket.temperature_sum, bucket.temperature_count),
            power_w=round(bucket.power_sum / bucket.power_count, 2) if bucket.power_count else None,
            running_process_count=bucket.running_process_count,
            compute_process_count=bucket.compute_process_count,
            graphics_process_count=bucket.graphics_process_count,
            processes=[],
            updated_at=bucket.captured_at,
        )
        for bucket in buckets.values()
    ]
    return sorted(snapshots, key=lambda snapshot: (snapshot.updated_at, snapshot.index))


def row_to_snapshot(row: aiosqlite.Row) -> GpuSnapshot:
    return GpuSnapshot(
        index=row["gpu_index"],
        uuid=row["gpu_uuid"],
        name=row["name"],
        utilization_gpu_percent=row["utilization_gpu_percent"],
        memory_used_mb=row["memory_used_mb"],
        memory_total_mb=row["memory_total_mb"],
        temperature_c=row["temperature_c"],
        power_w=row["power_w"],
        running_process_count=row["running_process_count"],
        compute_process_count=row["compute_process_count"],
        graphics_process_count=row["graphics_process_count"],
        processes=json.loads(row["process_summaries_json"] or "[]"),
        updated_at=datetime.fromisoformat(row["captured_at"]),
    )


def avg_int(total: int, count: int) -> int | None:
    if count == 0:
        return None
    return round(total / count)
