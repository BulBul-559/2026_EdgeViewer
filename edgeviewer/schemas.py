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


class EdgeKeepaliveMessage(BaseModel):
    type: Literal["keepalive"]
    node_id: str
    node_time: datetime
    gpu_count: int = Field(ge=0)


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
    granularity: str | None = None
    snapshots: list[GpuSnapshot]


class NodeEvent(BaseModel):
    id: int
    node_id: str | None
    event_type: str
    message: str | None
    created_at: datetime


class NodeEventsResponse(BaseModel):
    events: list[NodeEvent]


class CenterModeMessage(BaseModel):
    type: Literal["set_mode"]
    mode: Literal["active", "idle"]


class CenterHistoryRequest(BaseModel):
    type: Literal["history_request"]
    request_id: str
    node_id: str
    granularity: Literal["1min", "10min", "30min", "1h", "full"]
    since: datetime | None = None
    until: datetime | None = None
    limit: int = Field(default=200000, ge=1, le=200000)


class EdgeHistoryResponse(BaseModel):
    type: Literal["history_response"]
    request_id: str
    node_id: str
    granularity: str
    snapshots: list[GpuSnapshot]


class EdgeHistoryError(BaseModel):
    type: Literal["history_error"]
    request_id: str
    node_id: str
    message: str
