from __future__ import annotations

from datetime import UTC, datetime, timedelta

import aiosqlite
import pytest

from edgeviewer.db import EdgeViewerDB
from edgeviewer.schemas import EdgeHeartbeatMessage, GpuStatus, NodeRegistration


@pytest.mark.asyncio
async def test_ingest_heartbeat_supports_variable_gpu_count(tmp_path):
    db = EdgeViewerDB(tmp_path / "edgeviewer.db")
    await db.init()
    await db.upsert_node_registration(
        NodeRegistration(node_id="node-a", node_name="mixed-node", hostname="host-a", agent_version="0.1.0")
    )

    await db.ingest_heartbeat(
        EdgeHeartbeatMessage(
            type="heartbeat",
            node_id="node-a",
            node_time=datetime.now(UTC),
            gpu_count=2,
            gpus=[
                GpuStatus(
                    index=0,
                    uuid="GPU-a",
                    name="NVIDIA RTX 4090",
                    utilization_gpu_percent=15,
                    memory_used_mb=1024,
                    memory_total_mb=24564,
                    temperature_c=45,
                    power_w=80.5,
                    running_process_count=1,
                ),
                GpuStatus(
                    index=1,
                    uuid="GPU-b",
                    name="NVIDIA A100",
                    utilization_gpu_percent=0,
                    memory_used_mb=0,
                    memory_total_mb=81920,
                    temperature_c=35,
                    power_w=45.0,
                    running_process_count=0,
                ),
            ],
        )
    )

    nodes = await db.get_nodes()
    assert nodes[0]["gpu_count"] == 2
    assert [gpu["name"] for gpu in nodes[0]["gpus"]] == ["NVIDIA RTX 4090", "NVIDIA A100"]


@pytest.mark.asyncio
async def test_cleanup_old_snapshots_keeps_recent_data(tmp_path):
    db = EdgeViewerDB(tmp_path / "edgeviewer.db")
    await db.init()
    await db.upsert_node_registration(
        NodeRegistration(node_id="node-a", node_name="node", hostname="host", agent_version="0.1.0")
    )

    recent = datetime.now(UTC).isoformat()
    old = (datetime.now(UTC) - timedelta(days=8)).isoformat()
    async with aiosqlite.connect(db.path) as conn:
        for captured_at in (old, recent):
            await conn.execute(
                """
                INSERT INTO gpu_snapshots (
                    node_id, gpu_uuid, gpu_index, name, utilization_gpu_percent,
                    memory_used_mb, memory_total_mb, temperature_c, power_w,
                    running_process_count, captured_at
                )
                VALUES ('node-a', 'GPU-a', 0, 'GPU', 0, 0, 1, 30, 20, 0, ?)
                """,
                (captured_at,),
            )
        await conn.commit()

    deleted = await db.cleanup_old_snapshots(retention_days=7)
    history = await db.get_history("node-a", since=None, limit=10)
    assert deleted == 1
    assert len(history) == 1
    assert history[0]["updated_at"] == recent
