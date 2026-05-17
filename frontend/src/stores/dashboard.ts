import { defineStore } from 'pinia'
import { computed, ref } from 'vue'
import { dashboardWsUrl, fetchNodes } from '../api'
import type { DashboardMessage, NodeStatus } from '../types'

const TOKEN_KEY = 'edgeviewer.dashboardToken'

export const useDashboardStore = defineStore('dashboard', () => {
  const token = ref(localStorage.getItem(TOKEN_KEY) ?? 'dev-dashboard-token')
  const nodes = ref<NodeStatus[]>([])
  const connected = ref(false)
  const loading = ref(false)
  const error = ref<string | null>(null)
  const lastMessageAt = ref<string | null>(null)
  let ws: WebSocket | null = null
  let reconnectTimer: number | null = null

  const onlineNodes = computed(() => nodes.value.filter((node) => node.online).length)
  const totalGpus = computed(() => nodes.value.reduce((sum, node) => sum + node.gpus.length, 0))
  const busyGpus = computed(() =>
    nodes.value.reduce(
      (sum, node) => sum + node.gpus.filter((gpu) => gpu.running_process_count > 0 || (gpu.utilization_gpu_percent ?? 0) > 5).length,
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

  function connect() {
    disconnect()
    if (!token.value) {
      error.value = 'Missing dashboard token'
      return
    }
    ws = new WebSocket(dashboardWsUrl(token.value))
    ws.onopen = () => {
      connected.value = true
      error.value = null
    }
    ws.onclose = () => {
      connected.value = false
      reconnectTimer = window.setTimeout(connect, 3000)
    }
    ws.onerror = () => {
      error.value = 'Dashboard websocket disconnected'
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
    if (ws !== null) {
      ws.onclose = null
      ws.close()
      ws = null
    }
    connected.value = false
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
    onlineNodes,
    totalGpus,
    busyGpus,
    setToken,
    load,
    connect,
    disconnect,
    reconnectWithToken
  }
})
