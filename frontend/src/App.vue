<script setup lang="ts">
import { Activity, RefreshCw, Server, Thermometer, Zap } from '@lucide/vue'
import { darkTheme, NButton, NCard, NConfigProvider, NEmpty, NGrid, NGi, NIcon, NInput, NProgress, NTag } from 'naive-ui'
import { computed, onMounted } from 'vue'
import { useDashboardStore } from './stores/dashboard'
import type { GpuSnapshot } from './types'

const store = useDashboardStore()

const lastMessage = computed(() => (store.lastMessageAt ? new Date(store.lastMessageAt).toLocaleTimeString() : '暂无数据'))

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

onMounted(async () => {
  await store.load()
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
    </main>
  </n-config-provider>
</template>
