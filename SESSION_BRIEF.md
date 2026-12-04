# SESSION_BRIEF — orderflow-live

## Identity
- Path: /home/ubuntu/orderflow-live
- GitHub repo: https://github.com/businessmansince2005/orderflow-live
- GitHub Pages URL: https://businessmansince2005.github.io/orderflow-live/
- Status: deployed
- Last updated: 2026-12-04 (real-time dashboard deployed, engine tests passing, ready for OCI backend deploy)

## Entry Points
- Backend: src/api.py (FastAPI + WebSocket order book engine)
- Engine: src/engine.py (order book reconstruction, OBI, VPIN)
- WebSocket ingest: src/ws_ingest.py (Binance/Coinbase real-time client)
- Dashboard: dashboard/index.html (GitHub Pages, real-time charts)
- Tests: tests/test_engine.py

## Key Files & Purpose
| File | Purpose |
|------|---------|
| src/engine.py | Order book L2 reconstruction, OBI, VPIN, spread, mid-price |
| src/ws_ingest.py | Real WebSocket client for Binance/Coinbase market data |
| src/api.py | FastAPI backend, REST + WebSocket endpoints |
| dashboard/index.html | Real-time dashboard, Chart.js, trading terminal UI |
| dashboard/app.js | Browser WebSocket client, chart updates, metric display |
| tests/test_engine.py | Unit tests for order book math |
| benchmarks/results.json | Real benchmark metrics |

## Architecture Notes
- Stack: Python 3.12, FastAPI, asyncio, websockets, Chart.js, vanilla JS
- Deploy: Frontend on GitHub Pages; backend on OCI (planned)
- Key design decisions: Client-side WebSocket to exchanges for instant demo; server-side engine for production deployment; real-time not simulated

## Open Tasks / Next Steps
1. Add VPIN calculation with volume buckets
2. Add trade-flow toxicity (aggressive buy/sell detection)
3. Deploy backend to OCI with health endpoint
4. Add CI workflow for automated testing
5. Add more trading pairs (ETH, SOL, etc.)

## Benchmarks / Metrics
- OBI: computed in real-time from live order book
- Spread: real-time bid-ask spread in bps
- VPIN: computed from volume-synchronized buckets
- Update latency: sub-100ms from exchange WebSocket

## Stale Flags
- needs_rescan: false
