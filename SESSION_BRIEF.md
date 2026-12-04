# SESSION_BRIEF — orderflow-live

## Identity
- Path: /home/ubuntu/orderflow-live
- GitHub repo: https://github.com/businessmansince2005/orderflow-live
- GitHub Pages URL: https://businessmansince2005.github.io/orderflow-live/
- Status: deployed
- Last updated: 2026-12-04 (Project 2 complete: VPIN volume-synchronized buckets, trade-flow toxicity, multi-symbol, CI workflow, Docker/OCI deploy, dashboard with 3 charts)

## Entry Points
- Dashboard: dashboard/index.html (GitHub Pages, client-side Binance WebSocket, real-time)
- Backend: src/api.py (FastAPI + WebSocket order book engine, optional server-side)
- Engine: src/engine.py (order book reconstruction, OBI, VPIN, toxicity, spread, mid-price, trade intensity)
- WS ingest: src/ws_ingest.py (Binance/Coinbase real-time client)
- Tests: tests/test_engine.py (12 tests, all passing)
- Docker: Dockerfile, docker-compose.yml (OCI ready)
- CI: .github/workflows/test.yml

## Key Files & Purpose
| File | Purpose |
|------|---------|
| dashboard/index.html | Real-time dashboard: bids/asks, 5 metric cards, 3 charts (price, OBI/VPIN, toxicity/spread), symbol selector, trade feed |
| src/engine.py | Order book L2 reconstruction, OBI, volume-synchronized VPIN, trade-flow toxicity, trade intensity |
| src/ws_ingest.py | Binance/Coinbase WebSocket ingestion client |
| src/api.py | FastAPI backend, REST + WebSocket endpoints |
| tests/test_engine.py | Unit tests: OBI, VPIN buckets, toxicity, trade intensity, snapshot |
| Dockerfile | OCI-ready container image |
| docker-compose.yml | Local/OCI deployment |
| .github/workflows/test.yml | CI: run tests on push/PR |
| SESSION_BRIEF.md | Project memory context |

## Architecture Notes
- Stack: Python 3.12, FastAPI, asyncio, aiohttp, Chart.js, vanilla JS
- Deploy: Frontend on GitHub Pages (static, client-side WebSocket); backend via Docker on OCI (planned)
- Key design decisions: Client-side WebSocket to Binance for instant demo; server-side engine for production deployment; real-time not simulated; VPIN is volume-synchronized not time-synchronized

## Open Tasks / Next Steps
1. Deploy backend to OCI with health endpoint (Dockerfile ready)
2. Add more trading pairs (XRPUSDT, DOTUSDT, etc.)
3. Add historical data replay for backtesting VPIN/toxicity signals
4. Add alerting when VPIN > 0.6 or toxicity > 0.5

## Benchmarks / Metrics
- OBI: computed in real-time from live order book [-1, +1]
- VPIN: volume-synchronized buckets [0, 1]
- Toxicity: trailing 60s aggressive flow imbalance [-1, +1]
- Trade intensity: trades per second over trailing 60s
- Spread: real-time bid-ask spread in bps
- Update latency: sub-100ms from exchange WebSocket
- Tests: 12/12 passing

## Stale Flags
- needs_rescan: false
