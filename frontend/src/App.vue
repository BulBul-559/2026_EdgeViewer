<script setup lang="ts">
import { Activity, RefreshCw, Server, Thermometer, Zap } from '@lucide/vue'
import {
  darkTheme,
  NButton,
  NCard,
  NConfigProvider,
  NEmpty,
  NGrid,
  NGi,
  NIcon,
  NInput,
  NProgress,
  NSelect,
  NTabPane,
  NTabs,
  NTag
} from 'naive-ui'
import { computed, onMounted } from 'vue'
import { useDashboardStore } from './stores/dashboard'
import type { GpuSnapshot } from './types'

const store = useDashboardStore()

const lastMessage = computed(() => (store.lastMessageAt ? new Date(store.lastMessageAt).toLocaleTimeString() : '暂无数据'))
const nodeOptions = computed(() => store.nodes.map((node) => ({ label: node.node_name, value: node.node_id })))
const selectedHistoryNode = computed(() => store.nodes.find((node) => node.node_id === store.selectedHistoryNodeId) ?? store.nodes[0])
const gpuOptions = computed(() => [
  { label: '全部 GPU', value: 'all' },
  ...(selectedHistoryNode.value?.gpus ?? []).map((gpu) => ({ label: `GPU ${gpu.index}`, value: gpu.uuid }))
])
const granularityOptions = [
  { label: '1 分钟', value: '1min' },
  { label: '10 分钟', value: '10min' },
  { label: '30 分钟', value: '30min' },
  { label: '1 小时', value: '1h' },
  { label: '全量', value: 'full' }
]
const historyMetrics = [
  { key: 'utilization', label: 'GPU 利用率', unit: '%', max: 100 },
  { key: 'memory', label: '显存占用', unit: '%', max: 100 },
  { key: 'power', label: '功耗', unit: 'W' },
  { key: 'temperature', label: '温度', unit: '°C' }
]
const chartColors = ['#48c78e', '#f2b84b', '#6aa9ff', '#e36d6d', '#9f8cff', '#4cc9c0', '#d68adf', '#9ac75f']

function memoryPercent(gpu: GpuSnapshot) {
  if (gpu.memory_total_mb === 0) return 0
  return Math.round((gpu.memory_used_mb / gpu.memory_total_mb) * 100)
}

function gpuState(gpu: GpuSnapshot) {
  const util = gpu.utilization_gpu_percent ?? 0
  const memory = memoryPercent(gpu)
  if (gpu.compute_process_count > 0 || util >= 10 || memory >= 20) return '计算中'
  return '空闲'
}

function gpuStateType(gpu: GpuSnapshot) {
  return gpuState(gpu) === '计算中' ? 'warning' : 'success'
}

function formatMemory(mb: number) {
  if (mb >= 1024) return `${(mb / 1024).toFixed(1)} GB`
  return `${mb} MB`
}

function formatProcessUtil(value: number | null) {
  return value === null ? '-' : `${value}%`
}

function visibleProcesses(gpu: GpuSnapshot) {
  return gpu.processes.filter((process) => process.memory_used_mb >= 128 || (process.gpu_utilization_percent ?? 0) > 0)
}

function eventLabel(eventType: string) {
  const labels: Record<string, string> = {
    edge_connected: 'edge 已连接',
    edge_disconnected: 'edge 已断开',
    edge_timeout: '心跳超时',
    edge_error: 'edge 错误',
    dashboard_activity: '看板活跃状态'
  }
  return labels[eventType] ?? eventType
}

function formatTime(value: string | null) {
  return value ? new Date(value).toLocaleString() : '-'
}

function metricValue(snapshot: GpuSnapshot, key: string) {
  if (key === 'utilization') return snapshot.utilization_gpu_percent
  if (key === 'memory') return memoryPercent(snapshot)
  if (key === 'power') return snapshot.power_w
  if (key === 'temperature') return snapshot.temperature_c
  return null
}

interface ChartPoint {
  time: number
  value: number
}

interface ChartSeries {
  key: string
  label: string
  color: string
  index: number
  points: ChartPoint[]
}

function chartSeries(metricKey: string): ChartSeries[] {
  const groups = new Map<string, ChartSeries>()
  for (const snapshot of store.historySnapshots) {
    if (store.selectedHistoryGpu !== 'all' && snapshot.uuid !== store.selectedHistoryGpu) continue
    const value = metricValue(snapshot, metricKey)
    if (value === null || value === undefined) continue
    const series = groups.get(snapshot.uuid) ?? {
      key: snapshot.uuid,
      label: `GPU ${snapshot.index}`,
      color: chartColors[snapshot.index % chartColors.length],
      index: snapshot.index,
      points: []
    }
    series.points.push({
      time: new Date(snapshot.updated_at).getTime(),
      value
    })
    groups.set(snapshot.uuid, series)
  }
  return [...groups.values()]
    .map((series) => ({
      ...series,
      points: series.points.sort((a, b) => a.time - b.time)
    }))
    .sort((a, b) => a.index - b.index)
}

function chartBounds(metric: { key: string; max?: number }) {
  const points = chartSeries(metric.key).flatMap((series) => series.points)
  if (points.length === 0) return null
  const values = points.map((point) => point.value)
  return {
    minTime: Math.min(...points.map((point) => point.time)),
    maxTime: Math.max(...points.map((point) => point.time)),
    maxValue: metric.max ?? Math.max(...values, 1)
  }
}

function chartPath(metric: { key: string; max?: number }, series: ChartSeries) {
  if (series.points.length === 0) return ''
  const bounds = chartBounds(metric)
  if (!bounds) return ''
  const width = 640
  const height = 150
  const pad = 18
  const span = Math.max(bounds.maxTime - bounds.minTime, 1)
  return series.points
    .map((point) => {
      const x = pad + ((point.time - bounds.minTime) / span) * (width - pad * 2)
      const y = height - pad - (point.value / bounds.maxValue) * (height - pad * 2)
      return `${x.toFixed(1)},${y.toFixed(1)}`
    })
    .join(' ')
}

function latestMetric(metric: { key: string; unit: string }) {
  const snapshots = store.historySnapshots.filter(
    (snapshot) => store.selectedHistoryGpu === 'all' || snapshot.uuid === store.selectedHistoryGpu
  )
  const latestTime = snapshots.map((snapshot) => snapshot.updated_at).sort().at(-1)
  if (!latestTime) return '-'
  const values = snapshots
    .filter((snapshot) => snapshot.updated_at === latestTime)
    .map((snapshot) => metricValue(snapshot, metric.key))
    .filter((value): value is number => value !== null && value !== undefined)
  if (values.length === 0) return '-'
  const value = values.reduce((sum, item) => sum + item, 0) / values.length
  return `${value.toFixed(metric.unit === '%' ? 0 : 1)} ${metric.unit}`
}

function chartSeriesCount(metricKey: string) {
  return chartSeries(metricKey).length
}

onMounted(async () => {
  await store.load()
  if (!store.selectedHistoryNodeId && store.nodes.length > 0) {
    store.selectedHistoryNodeId = store.nodes[0].node_id
  }
  await store.loadEvents()
  store.connect()
})
</script>

<template>
  <n-config-provider :theme="darkTheme">
    <main class="app-shell">
      <header class="topbar">
        <div class="brand">
          <n-icon :component="Activity" size="26" />
          <div>
            <h1>EdgeViewer</h1>
            <p>{{ store.onlineNodes }} 台节点在线 · {{ store.busyGpus }}/{{ store.totalGpus }} 张 GPU 计算中</p>
          </div>
        </div>

        <div class="toolbar">
          <n-tag :type="store.connected ? 'success' : 'error'" round>
            {{ store.connected ? '实时连接' : '已断开' }}
          </n-tag>
          <n-input
            v-model:value="store.token"
            class="token-input"
            type="password"
            show-password-on="mousedown"
            placeholder="看板访问令牌"
            @change="store.setToken"
          />
          <n-button :loading="store.loading" secondary circle title="刷新" @click="store.reconnectWithToken">
            <template #icon>
              <n-icon :component="RefreshCw" />
            </template>
          </n-button>
        </div>
      </header>

      <section v-if="store.error" class="error-band">
        {{ store.error }}
      </section>

      <section class="summary-grid">
        <div class="metric">
          <span>节点</span>
          <strong>{{ store.onlineNodes }}/{{ store.nodes.length }}</strong>
        </div>
        <div class="metric">
          <span>GPU</span>
          <strong>{{ store.totalGpus }}</strong>
        </div>
        <div class="metric">
          <span>计算中</span>
          <strong>{{ store.busyGpus }}</strong>
        </div>
        <div class="metric">
          <span>最近更新</span>
          <strong>{{ lastMessage }}</strong>
        </div>
      </section>

      <n-tabs class="main-tabs" type="line" animated>
        <n-tab-pane name="live" tab="实时看板">
          <n-empty v-if="store.nodes.length === 0 && !store.loading" description="暂无节点连接" />

          <section class="node-list">
            <n-card v-for="node in store.nodes" :key="node.node_id" class="node-card" :bordered="false">
              <template #header>
                <div class="node-header">
                  <div class="node-title">
                    <n-icon :component="Server" />
                    <div>
                      <h2>{{ node.node_name }}</h2>
                      <p>{{ node.hostname }} · {{ node.gpu_count }} 张 GPU · agent {{ node.agent_version }}</p>
                    </div>
                  </div>
                  <n-tag :type="node.online ? 'success' : 'error'" round>{{ node.online ? '在线' : '离线' }}</n-tag>
                </div>
              </template>

              <n-grid cols="1 s:2 m:3 l:4 xl:4 2xl:4" responsive="screen" :x-gap="14" :y-gap="14">
                <n-gi v-for="gpu in node.gpus" :key="gpu.uuid">
                  <div class="gpu-tile">
                    <div class="gpu-top">
                      <div>
                        <strong>GPU {{ gpu.index }}</strong>
                        <span>{{ gpu.name }}</span>
                      </div>
                      <n-tag :type="gpuStateType(gpu)" size="small" round>{{ gpuState(gpu) }}</n-tag>
                    </div>

                    <div class="gpu-meter">
                      <div>
                        <span>利用率</span>
                        <b>{{ gpu.utilization_gpu_percent ?? 0 }}%</b>
                      </div>
                      <n-progress
                        type="line"
                        :percentage="gpu.utilization_gpu_percent ?? 0"
                        :height="8"
                        :border-radius="4"
                        :show-indicator="false"
                        color="#48c78e"
                        rail-color="#2f3634"
                      />
                    </div>

                    <div class="gpu-meter">
                      <div>
                        <span>显存</span>
                        <b>{{ formatMemory(gpu.memory_used_mb) }} / {{ formatMemory(gpu.memory_total_mb) }}</b>
                      </div>
                      <n-progress
                        type="line"
                        :percentage="memoryPercent(gpu)"
                        :height="8"
                        :border-radius="4"
                        :show-indicator="false"
                        color="#f2b84b"
                        rail-color="#3a3324"
                      />
                    </div>

                    <div class="gpu-facts">
                      <span>
                        <n-icon :component="Thermometer" />
                        {{ gpu.temperature_c ?? '-' }}°C
                      </span>
                      <span>
                        <n-icon :component="Zap" />
                        {{ gpu.power_w ?? '-' }} W
                      </span>
                      <span>{{ gpu.compute_process_count }} 计算进程</span>
                    </div>

                    <div v-if="visibleProcesses(gpu).length > 0" class="process-list">
                      <div v-for="process in visibleProcesses(gpu)" :key="process.user" class="process-row">
                        <span>{{ process.user }}</span>
                        <b>{{ formatMemory(process.memory_used_mb) }}</b>
                        <b>{{ formatProcessUtil(process.gpu_utilization_percent) }}</b>
                      </div>
                    </div>
                  </div>
                </n-gi>
              </n-grid>
            </n-card>
          </section>
        </n-tab-pane>

        <n-tab-pane name="events" tab="节点事件">
          <section class="panel-tools">
            <n-button secondary :loading="store.eventsLoading" @click="store.loadEvents">刷新事件</n-button>
          </section>
          <section class="event-list">
            <div v-for="event in store.events" :key="event.id" class="event-row">
              <span>{{ formatTime(event.created_at) }}</span>
              <strong>{{ eventLabel(event.event_type) }}</strong>
              <p>{{ event.message ?? '-' }}</p>
            </div>
          </section>
        </n-tab-pane>

        <n-tab-pane name="history" tab="历史曲线">
          <section class="panel-tools history-tools">
            <n-select v-model:value="store.selectedHistoryNodeId" class="selector" :options="nodeOptions" placeholder="选择节点" />
            <n-select v-model:value="store.selectedHistoryGpu" class="selector" :options="gpuOptions" />
            <n-select v-model:value="store.historyGranularity" class="selector" :options="granularityOptions" />
            <n-button type="primary" :loading="store.historyLoading" @click="store.loadHistory">同步历史</n-button>
          </section>
          <section v-if="store.historyError" class="error-band">
            {{ store.historyError }}
          </section>
          <n-empty v-if="store.historySnapshots.length === 0 && !store.historyLoading" description="点击同步历史数据" />
          <section v-else class="chart-grid">
            <div v-for="metric in historyMetrics" :key="metric.key" class="chart-card">
              <div class="chart-head">
                <span>{{ metric.label }}</span>
                <strong>{{ latestMetric(metric) }}</strong>
              </div>
              <svg viewBox="0 0 640 150" preserveAspectRatio="none" class="history-chart">
                <polyline
                  v-for="series in chartSeries(metric.key)"
                  :key="series.key"
                  :points="chartPath(metric, series)"
                  fill="none"
                  :stroke="series.color"
                  stroke-width="3"
                />
              </svg>
              <div v-if="chartSeriesCount(metric.key) > 1" class="chart-legend">
                <span v-for="series in chartSeries(metric.key)" :key="series.key">
                  <i :style="{ background: series.color }" />
                  {{ series.label }}
                </span>
              </div>
            </div>
          </section>
        </n-tab-pane>
      </n-tabs>
    </main>
  </n-config-provider>
</template>
