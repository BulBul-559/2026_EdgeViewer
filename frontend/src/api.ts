import type { NodesResponse } from './types'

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
    throw new Error(`Failed to load nodes: ${response.status}`)
  }
  return response.json()
}

export function dashboardWsUrl(token: string): string {
  const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:'
  const url = new URL('/ws/dashboard', `${protocol}//${window.location.host}`)
  url.searchParams.set('token', token)
  return url.toString()
}
