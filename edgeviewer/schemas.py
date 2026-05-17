from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class GpuStatus(BaseModel):
    index: int
    uuid: str
    name: str
    utilization_gpu_percent: int | None = Field(default=None, ge=0, le=100)
    memory_used_mb: int = Field(ge=0)
    memory_total_mb: int = Field(ge=0)
    temperature_c: int | None = None
    power_w: float | None = None
    running_process_count: int = Field(default=0, ge=0)
    compute_process_count: int = Field(default=0, ge=0)
    graphics_process_count: int = Field(default=0, ge=0)
    processes: list["GpuProcessSummary"] = Field(default_factory=list)


class GpuProcessSummary(BaseModel):
    user: str
    memory_used_mb: int = Field(ge=0)
    gpu_utilization_percent: int | None = Field(default=None, ge=0, le=100)


class NodeRegistration(BaseModel):
    node_id: str = Field(min_length=3, max_length=128)
    node_name: str = Field(min_length=1, max_length=128)
    hostname: str = Field(min_length=1, max_length=255)
    agent_version: str = Field(min_length=1, max_length=32)


class EdgeRegisterMessage(BaseModel):
    type: Literal["register"]
    node: NodeRegistration


class EdgeHeartbeatMessage(BaseModel):
    type: Literal["heartbeat"]
    node_id: str
    node_time: datetime
    gpu_count: int = Field(ge=0)
    gpus: list[GpuStatus]


class GpuSnapshot(GpuStatus):
    updated_at: datetime


class NodeStatus(BaseModel):
    node_id: str
    node_name: str
    hostname: str
    agent_version: str
    first_seen: datetime
    last_seen: datetime | None
    online: bool
    gpu_count: int
    gpus: list[GpuSnapshot]


class NodesResponse(BaseModel):
    nodes: list[NodeStatus]


class HistoryResponse(BaseModel):
    node_id: str
    snapshots: list[GpuSnapshot]
