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

也可以使用配置文件启动：

```bash
cp configs/center.yaml.example configs/center.yaml
uv run edgeviewer center --config configs/center.yaml
```

另开一个终端启动 edge：

```bash
uv run edgeviewer edge \
  --server-url ws://127.0.0.1:8000/ws/edge \
  --edge-token dev-edge-token \
  --node-name local-8x4090
```

edge 也支持配置文件：

```bash
cp configs/edge.yaml.example configs/edge.yaml
uv run edgeviewer edge --config configs/edge.yaml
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
- edge 每 5 秒采集一次 GPU 状态，并缓存到本地 SQLite。
- 有看板窗口在线时，center 会通知 edge 切换到 5 秒详细上报。
- 没有看板窗口在线时，edge 切换到 30 秒保活上报，减少通信压力。
- 历史曲线由 center 主动向在线 edge 拉取，支持 `1min`、`10min`、`30min`、`1h` 和 `full` 粒度。
- 历史曲线支持按 GPU 划分；默认显示全部 GPU 分线，也可以选择单张 GPU 查看。
- edge 本地日志默认写入 `logs/edge.log`，用于排查断线重连、NVML 和历史同步问题。
- 看板显示 `空闲` 和 `计算中` 两种状态；只有 Xorg/gdm 等图形常驻进程时仍视为空闲。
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

## systemd 模板

仓库提供两个模板：

- `deploy/systemd/edgeviewer-center.service`
- `deploy/systemd/edgeviewer-edge.service`

建议部署时把项目放到 `/opt/EdgeViewer`，把配置放到 `/etc/edgeviewer/`：

```bash
sudo mkdir -p /etc/edgeviewer
sudo cp configs/center.yaml.example /etc/edgeviewer/center.yaml
sudo cp configs/edge.yaml.example /etc/edgeviewer/edge.yaml
```

按实际路径、用户和 token 修改配置后，再安装服务：

```bash
sudo cp deploy/systemd/edgeviewer-center.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now edgeviewer-center
```

edge 机器同理安装 `edgeviewer-edge.service`。
