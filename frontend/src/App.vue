<script setup lang="ts">
import { Activity, RefreshCw, Server, Thermometer, Zap } from '@vicons/lucide'
import { darkTheme, NButton, NCard, NConfigProvider, NEmpty, NGrid, NGi, NIcon, NInput, NProgress, NTag } from 'naive-ui'
import { computed, onMounted } from 'vue'
import { useDashboardStore } from './stores/dashboard'
import type { GpuSnapshot } from './types'

const store = useDashboardStore()

const lastMessage = computed(() => (store.lastMessageAt ? new Date(store.lastMessageAt).toLocaleTimeString() : 'No data'))

function memoryPercent(gpu: GpuSnapshot) {
  if (gpu.memory_total_mb === 0) return 0
  return Math.round((gpu.memory_used_mb / gpu.memory_total_mb) * 100)
}

function gpuState(gpu: GpuSnapshot) {
  const util = gpu.utilization_gpu_percent ?? 0
  if (gpu.running_process_count > 0 || util > 5) return 'Busy'
  return 'Idle'
}

function gpuStateType(gpu: GpuSnapshot) {
  return gpuState(gpu) === 'Busy' ? 'warning' : 'success'
}

function formatMemory(mb: number) {
  if (mb >= 1024) return `${(mb / 1024).toFixed(1)} GB`
  return `${mb} MB`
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
            <p>{{ store.onlineNodes }} online nodes · {{ store.busyGpus }}/{{ store.totalGpus }} GPUs busy</p>
          </div>
        </div>

        <div class="toolbar">
          <n-tag :type="store.connected ? 'success' : 'error'" round>
            {{ store.connected ? 'Live' : 'Offline' }}
          </n-tag>
          <n-input
            v-model:value="store.token"
            class="token-input"
            type="password"
            show-password-on="mousedown"
            placeholder="Dashboard token"
            @change="store.setToken"
          />
          <n-button :loading="store.loading" secondary circle title="Refresh" @click="store.reconnectWithToken">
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
          <span>Nodes</span>
          <strong>{{ store.onlineNodes }}/{{ store.nodes.length }}</strong>
        </div>
        <div class="metric">
          <span>GPUs</span>
          <strong>{{ store.totalGpus }}</strong>
        </div>
        <div class="metric">
          <span>Busy</span>
          <strong>{{ store.busyGpus }}</strong>
        </div>
        <div class="metric">
          <span>Last update</span>
          <strong>{{ lastMessage }}</strong>
        </div>
      </section>

      <n-empty v-if="store.nodes.length === 0 && !store.loading" description="No nodes connected" />

      <section class="node-list">
        <n-card v-for="node in store.nodes" :key="node.node_id" class="node-card" :bordered="false">
          <template #header>
            <div class="node-header">
              <div class="node-title">
                <n-icon :component="Server" />
                <div>
                  <h2>{{ node.node_name }}</h2>
                  <p>{{ node.hostname }} · {{ node.gpu_count }} GPUs · agent {{ node.agent_version }}</p>
                </div>
              </div>
              <n-tag :type="node.online ? 'success' : 'error'" round>{{ node.online ? 'Online' : 'Offline' }}</n-tag>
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
                    <span>Utilization</span>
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
                    <span>Memory</span>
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
                  <span>{{ gpu.running_process_count }} procs</span>
                </div>
              </div>
            </n-gi>
          </n-grid>
        </n-card>
      </section>
    </main>
  </n-config-provider>
</template>
