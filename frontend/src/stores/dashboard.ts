import { defineStore } from 'pinia'
import { computed, ref } from 'vue'
import { dashboardWsUrl, fetchEvents, fetchHistory, fetchNodes } from '../api'
import type { DashboardMessage, GpuSnapshot, NodeEvent, NodeStatus } from '../types'

const TOKEN_KEY = 'edgeviewer.dashboardToken'

export const useDashboardStore = defineStore('dashboard', () => {
  const token = ref(localStorage.getItem(TOKEN_KEY) ?? 'dev-dashboard-token')
  const nodes = ref<NodeStatus[]>([])
  const connected = ref(false)
  const loading = ref(false)
  const error = ref<string | null>(null)
  const lastMessageAt = ref<string | null>(null)
  const events = ref<NodeEvent[]>([])
  const eventsLoading = ref(false)
  const historySnapshots = ref<GpuSnapshot[]>([])
  const historyLoading = ref(false)
  const historyError = ref<string | null>(null)
  const historyGranularity = ref('1min')
  const selectedHistoryNodeId = ref<string | null>(null)
  const selectedHistoryGpu = ref('all')
  let ws: WebSocket | null = null
  let reconnectTimer: number | null = null
  let heartbeatTimer: number | null = null

  const onlineNodes = computed(() => nodes.value.filter((node) => node.online).length)
  const totalGpus = computed(() => nodes.value.reduce((sum, node) => sum + node.gpus.length, 0))
  const busyGpus = computed(() =>
    nodes.value.reduce(
      (sum, node) =>
        sum +
        node.gpus.filter((gpu) => {
          const memoryPercent = gpu.memory_total_mb === 0 ? 0 : (gpu.memory_used_mb / gpu.memory_total_mb) * 100
          return gpu.compute_process_count > 0 || (gpu.utilization_gpu_percent ?? 0) >= 10 || memoryPercent >= 20
        }).length,
      0
    )
  )

  function setToken(value: string) {
    token.value = value.trim()
    localStorage.setItem(TOKEN_KEY, token.value)
  }

  async function load() {
    loading.value = true
    error.value = null
    try {
      const response = await fetchNodes(token.value)
      nodes.value = response.nodes
    } catch (err) {
      error.value = err instanceof Error ? err.message : String(err)
    } finally {
      loading.value = false
    }
  }

  async function loadEvents() {
    eventsLoading.value = true
    error.value = null
    try {
      const response = await fetchEvents(token.value)
      events.value = response.events
    } catch (err) {
      error.value = err instanceof Error ? err.message : String(err)
    } finally {
      eventsLoading.value = false
    }
  }

  async function loadHistory() {
    const nodeId = selectedHistoryNodeId.value ?? nodes.value[0]?.node_id
    if (!nodeId) {
      historyError.value = '请先连接一个节点'
      return
    }
    selectedHistoryNodeId.value = nodeId
    historyLoading.value = true
    historyError.value = null
    try {
      const response = await fetchHistory(token.value, nodeId, historyGranularity.value)
      historySnapshots.value = response.snapshots
    } catch (err) {
      historyError.value = err instanceof Error ? err.message : String(err)
    } finally {
      historyLoading.value = false
    }
  }

  function connect() {
    disconnect()
    if (!token.value) {
      error.value = '缺少看板访问令牌'
      return
    }
    ws = new WebSocket(dashboardWsUrl(token.value))
    ws.onopen = () => {
      connected.value = true
      error.value = null
      heartbeatTimer = window.setInterval(() => {
        if (ws?.readyState === WebSocket.OPEN) {
          ws.send('ping')
        }
      }, 10000)
    }
    ws.onclose = () => {
      connected.value = false
      clearHeartbeat()
      reconnectTimer = window.setTimeout(connect, 3000)
    }
    ws.onerror = () => {
      error.value = '看板实时连接已断开'
    }
    ws.onmessage = (event) => {
      lastMessageAt.value = new Date().toISOString()
      const message = JSON.parse(event.data) as DashboardMessage
      if (message.type === 'snapshot') {
        nodes.value = message.nodes
      }
      if (message.type === 'node_update' && message.node) {
        const index = nodes.value.findIndex((node) => node.node_id === message.node?.node_id)
        if (index >= 0) {
          nodes.value[index] = message.node
        } else {
          nodes.value.push(message.node)
        }
        nodes.value = [...nodes.value].sort((a, b) => Number(b.online) - Number(a.online) || a.node_name.localeCompare(b.node_name))
      }
    }
  }

  function disconnect() {
    if (reconnectTimer !== null) {
      window.clearTimeout(reconnectTimer)
      reconnectTimer = null
    }
    clearHeartbeat()
    if (ws !== null) {
      ws.onclose = null
      ws.close()
      ws = null
    }
    connected.value = false
  }

  function clearHeartbeat() {
    if (heartbeatTimer !== null) {
      window.clearInterval(heartbeatTimer)
      heartbeatTimer = null
    }
  }

  async function reconnectWithToken() {
    disconnect()
    await load()
    connect()
  }

  return {
    token,
    nodes,
    connected,
    loading,
    error,
    lastMessageAt,
    events,
    eventsLoading,
    historySnapshots,
    historyLoading,
    historyError,
    historyGranularity,
    selectedHistoryNodeId,
    selectedHistoryGpu,
    onlineNodes,
    totalGpus,
    busyGpus,
    setToken,
    load,
    loadEvents,
    loadHistory,
    connect,
    disconnect,
    reconnectWithToken
  }
})
