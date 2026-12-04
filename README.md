# orderflow-live

Real-time cryptocurrency order flow and market microstructure analyzer. Connects to live exchange WebSocket feeds (Binance, Coinbase), reconstructs the Level 2 order book, computes Order Book Imbalance (OBI), Volume-Synchronized Probability of Informed Trading (VPIN), spread, mid-price, and trade-flow toxicity — all in real time with a live trading-terminal dashboard.

## Why this exists

Most junior resumes show wrapper apps, naive PyTorch scripts, or simulated backtests. This is **production-grade market infrastructure**: real WebSocket ingestion, real-time order book reconstruction, microstructure signal computation, and a live dashboard. Built to match what Talos, Geneva Trading, and Samsung Semiconductor actually hire for — low-latency systems, market data processing, and real-time analytics.

## What it measures (in real time)

| Metric | Description |
|--------|-------------|
| OBI | Order Book Imbalance — buy vs sell pressure at top of book |
| Spread | Best bid-ask spread (basis points) |
| Mid Price | Real-time midpoint of best bid/ask |
| VPIN | Volume-Synchronized Probability of Informed Trading (toxicity) |
| Trade Intensity | Trades per second, buy/sell ratio |
| Order Book Depth | Cumulative volume at bid/ask levels |

## Architecture

```
┌─────────────────────────────────────────────────────────────┐
│  Exchange WebSocket (Binance / Coinbase)                    │
│  wss://stream.binance.com:9443/ws/btcusdt@depth@100ms       │
└──────────────────────┬──────────────────────────────────────┘
                       │ real-time L2 updates
┌──────────────────────▼──────────────────────────────────────┐
│  Python Backend (FastAPI) — src/                            │
│  • Order book reconstruction (L2, price levels)             │
│  • OBI / VPIN / spread / mid-price computation              │
│  • WebSocket broadcast to connected clients                 │
│  • REST API for historical snapshots                        │
└──────────────────────┬──────────────────────────────────────┘
                       │ WebSocket / JSON
┌──────────────────────▼──────────────────────────────────────┐
│  Dashboard (GitHub Pages) — dashboard/                      │
│  • Real-time Chart.js visualizations                        │
│  • Trading-terminal dark theme UI                           │
│  • Live OBI, VPIN, spread, trade feed                       │
└─────────────────────────────────────────────────────────────┘
```

## Quick start

### Backend (local)
```bash
pip install -r requirements.txt
python src/api.py
# WebSocket at ws://localhost:8000/ws
# REST at http://localhost:8000/metrics
```

### Dashboard (GitHub Pages)
Open `dashboard/index.html` — connects to live exchange WebSocket directly from browser (no backend required for demo), or to your FastAPI backend if running.

## Deploy

- **Frontend:** GitHub Pages at `https://businessmansince2005.github.io/orderflow-live/`
- **Backend:** Deploy `src/api.py` to OCI, Railway, or any Python host

## Stack

Python 3.12 · FastAPI · asyncio · websockets · Chart.js · GitHub Pages

## License

MIT
