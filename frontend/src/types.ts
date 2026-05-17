export interface GpuProcessSummary {
  user: string
  memory_used_mb: number
  gpu_utilization_percent: number | null
}

export interface GpuSnapshot {
  index: number
  uuid: string
  name: string
  utilization_gpu_percent: number | null
  memory_used_mb: number
  memory_total_mb: number
  temperature_c: number | null
  power_w: number | null
  running_process_count: number
  compute_process_count: number
  graphics_process_count: number
  processes: GpuProcessSummary[]
  updated_at: string
}

export interface NodeStatus {
  node_id: string
  node_name: string
  hostname: string
  agent_version: string
  first_seen: string
  last_seen: string | null
  online: boolean
  gpu_count: number
  gpus: GpuSnapshot[]
}

export interface NodesResponse {
  nodes: NodeStatus[]
}

export interface NodeEvent {
  id: number
  node_id: string | null
  event_type: string
  message: string | null
  created_at: string
}

export interface NodeEventsResponse {
  events: NodeEvent[]
}

export interface HistoryResponse {
  node_id: string
  granularity: string | null
  snapshots: GpuSnapshot[]
}

export type DashboardMessage =
  | { type: 'snapshot'; nodes: NodeStatus[] }
  | { type: 'node_update'; node: NodeStatus | null }
