# EdgeViewer

EdgeViewer is a first-stage prototype for monitoring GPU servers from a central dashboard. It has two modes:

- `center`: FastAPI + WebSocket + SQLite server and dashboard API.
- `edge`: NVML-based GPU collector that connects to the center and sends a heartbeat every 5 seconds.

The first version only monitors GPU state. It does not run jobs, manage queues, or kill processes.

## Quick Start

Install backend dependencies:

```bash
uv sync --extra dev
```

Install frontend dependencies:

```bash
cd frontend
npm install
```

Start the center:

```bash
uv run edgeviewer center \
  --host 0.0.0.0 \
  --port 8000 \
  --dashboard-token dev-dashboard-token \
  --edge-token dev-edge-token
```

Start the edge agent in another terminal:

```bash
uv run edgeviewer edge \
  --server-url ws://127.0.0.1:8000/ws/edge \
  --edge-token dev-edge-token \
  --node-name local-8x4090
```

Start the frontend:

```bash
cd frontend
npm run dev -- --host 0.0.0.0
```

Open the Vite URL and use `dev-dashboard-token` as the dashboard token.

## Environment Variables

The CLI flags can also be provided with environment variables:

- `DASHBOARD_TOKEN`
- `EDGE_TOKEN`
- `EDGEVIEWER_DB_PATH`
- `EDGEVIEWER_RETENTION_DAYS`
- `EDGEVIEWER_OFFLINE_TIMEOUT_SECONDS`

## Notes

- The center stores snapshots in SQLite and removes data older than 7 days by default.
- Nodes are identified by `node_id`; GPUs are identified by NVML UUID, so mixed GPU counts and models are supported.
- For production deployment, put HTTPS/WSS and access control in front of the center. The app already keeps edge and dashboard tokens separate.
