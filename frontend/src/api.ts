import type { HistoryResponse, NodeEventsResponse, NodesResponse } from './types'

export function authHeaders(token: string): HeadersInit {
  return {
    Authorization: `Bearer ${token}`
  }
}

export async function fetchNodes(token: string): Promise<NodesResponse> {
  const response = await fetch('/api/nodes', {
    headers: authHeaders(token)
  })
  if (!response.ok) {
    throw new Error(`加载节点失败：${response.status}`)
  }
  return response.json()
}

export async function fetchEvents(token: string, limit = 200): Promise<NodeEventsResponse> {
  const url = new URL('/api/events', window.location.origin)
  url.searchParams.set('limit', String(limit))
  const response = await fetch(url, {
    headers: authHeaders(token)
  })
  if (!response.ok) {
    throw new Error(`加载节点事件失败：${response.status}`)
  }
  return response.json()
}

export async function fetchHistory(token: string, nodeId: string, granularity: string): Promise<HistoryResponse> {
  const url = new URL(`/api/nodes/${encodeURIComponent(nodeId)}/history`, window.location.origin)
  url.searchParams.set('granularity', granularity)
  url.searchParams.set('limit', granularity === 'full' ? '200000' : '4000')
  const response = await fetch(url, {
    headers: authHeaders(token)
  })
  if (!response.ok) {
    throw new Error(`拉取历史数据失败：${response.status}`)
  }
  return response.json()
}

export function dashboardWsUrl(token: string): string {
  const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:'
  const url = new URL('/ws/dashboard', `${protocol}//${window.location.host}`)
  url.searchParams.set('token', token)
  return url.toString()
}
