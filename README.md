# EdgeViewer

EdgeViewer 是一个 GPU 服务器中心看板原型，用来监控多台边缘 GPU 服务器的状态。当前第一阶段只做状态监测，不做任务队列、任务执行或进程管理。

项目采用单仓库、双运行模式：

- `center`：中心服务，提供 FastAPI HTTP API、WebSocket、SQLite 存储和前端看板入口。
- `edge`：边缘采集器，使用 NVML 采集本机 GPU 状态，并每 5 秒主动上报给 center。

## 快速开始

安装 Python 依赖：

```bash
uv sync --extra dev
```

安装前端依赖：

```bash
cd frontend
npm install
```

启动 center：

```bash
uv run edgeviewer center \
  --host 0.0.0.0 \
  --port 8000 \
  --dashboard-token dev-dashboard-token \
  --edge-token dev-edge-token
```

另开一个终端启动 edge：

```bash
uv run edgeviewer edge \
  --server-url ws://127.0.0.1:8000/ws/edge \
  --edge-token dev-edge-token \
  --node-name local-8x4090
```

启动前端开发服务：

```bash
cd frontend
npm run dev -- --host 0.0.0.0
```

打开 Vite 输出的地址，默认本机是：

```text
http://127.0.0.1:5173/
```

看板访问令牌填写：

```text
dev-dashboard-token
```

## 常用命令

运行后端测试：

```bash
uv run pytest
```

构建前端：

```bash
cd frontend
npm run build
```

## 环境变量

CLI 参数也可以通过环境变量提供：

- `DASHBOARD_TOKEN`
- `EDGE_TOKEN`
- `EDGEVIEWER_DB_PATH`
- `EDGEVIEWER_RETENTION_DAYS`
- `EDGEVIEWER_OFFLINE_TIMEOUT_SECONDS`

## 当前能力

- center 使用 SQLite 保存节点、GPU 最新状态、GPU 历史快照和节点事件。
- edge 每 5 秒上报一次 GPU 基本信息，包括利用率、显存、温度、功耗和运行进程数量。
- 看板按 `空闲`、`图形占用`、`计算中` 三档显示 GPU 状态。
- edge 只上报轻量进程摘要：按用户聚合后的显存占用和 GPU 占用，不上传 PID、命令行或完整进程列表。
- 默认保留最近 7 天 GPU 快照。
- 节点使用 `node_id` 稳定识别。
- GPU 使用 NVML UUID 稳定识别，不假设固定是 8 张卡或固定型号。
- dashboard token 和 edge token 分开，方便后续公网部署。

## 阶段边界

- 当前版本只监控 GPU 状态。
- 当前版本不提交任务、不执行命令、不杀进程。
- 公网 HTTPS/WSS、宝塔面板和 Nginx 配置不在代码内处理，部署时在外层完成。
- 下一阶段可以在现有 center/edge 协议上增加任务队列和调度能力。
