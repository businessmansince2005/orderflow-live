# orderflow-live

Real-time cryptocurrency order flow and market microstructure analyzer. Connects to live Binance WebSocket feeds, reconstructs the Level 2 order book, computes Order Book Imbalance (OBI), Volume-Synchronized Probability of Informed Trading (VPIN), trade-flow toxicity, spread, mid-price, and trade intensity — all in real time with a live trading-terminal dashboard.

## Why this exists

Most junior resumes show wrapper apps, naive PyTorch scripts, or simulated backtests. This is **production-grade market infrastructure**: real WebSocket ingestion, real-time order book reconstruction, microstructure signal computation, and a live dashboard. Built to match what Talos, Geneva Trading, and Geneva Trading actually hire for — low-latency systems, market data processing, and real-time analytics.

## What it measures (in real time)

| Metric | Description | Range |
|--------|-------------|-------|
| OBI | Order Book Imbalance — buy vs sell pressure at top of book | [-1, +1] |
| Spread | Best bid-ask spread (basis points) | bps |
| Mid Price | Real-time midpoint of best bid/ask | USD |
| VPIN | Volume-Synchronized Probability of Informed Trading (toxicity) | [0, 1] |
| Toxicity | Aggressive buy/sell flow imbalance | [-1, +1] |
| Trade Intensity | Trades per second over trailing 60s | trades/s |
| Order Book Depth | Cumulative volume at bid/ask levels | asset units |

## Architecture

```
┌─────────────────────────────────────────────────────────────┐
│  Binance WebSocket (public, no API key)                     │
│  wss://stream.binance.com:9443/ws/{symbol}@depth@100ms      │
│  wss://stream.binance.com:9443/ws/{symbol}@aggTrade         │
└──────────────────────┬──────────────────────────────────────┘
                       │ real-time L2 depth + aggTrade
┌──────────────────────▼──────────────────────────────────────┐
│  Dashboard (GitHub Pages, client-side WebSocket)            │
│  • Order book L2 reconstruction in browser                  │
│  • OBI / VPIN / toxicity / trade intensity computed live    │
│  • Chart.js: mid price, OBI/VPIN, toxicity/spread           │
│  • Symbol selector: BTCUSDT, ETHUSDT, SOLUSDT, ADA, DOGE    │
└─────────────────────────────────────────────────────────────┘
```

Optional backend (FastAPI) for server-side deployment:

```
┌─────────────────────────────────────────────────────────────┐
│  Binance / Coinbase WebSocket                               │
└──────────────────────┬──────────────────────────────────────┘
                       │
┌──────────────────────▼──────────────────────────────────────┐
│  Python Backend (FastAPI) — src/api.py                      │
│  • Order book engine (src/engine.py)                        │
│  • WS ingestion (src/ws_ingest.py)                          │
│  • REST: GET /metrics/{symbol}, GET /health                 │
│  • WS: /ws, /ws/{symbol}                                    │
│  • Deploy: Docker + OCI                                     │
└─────────────────────────────────────────────────────────────┘
```

## Quick start

### Dashboard (GitHub Pages — works immediately)

Open: `https://businessmansince2005.github.io/orderflow-live/`

Connects directly to Binance public WebSocket from your browser. No backend, no API key, no signup required.

### Backend (local, optional)

```bash
pip install -r requirements.txt
python -m uvicorn src.api:app --reload --host 0.0.0.0 --port 8000

# Health check
curl http://localhost:8000/health

# Metrics for a symbol
curl http://localhost:8000/metrics/BTCUSDT
```

### Backend (Docker / OCI)

```bash
docker build -t orderflow-live .
docker run -p 8000:8000 orderflow-live

# Or with docker-compose
docker-compose up -d
```

### Run tests

```bash
PYTHONPATH=. python3 tests/test_engine.py
```

## Engineering notes

### VPIN (Volume-Synchronized Probability of Informed Trading)

VPIN buckets are **volume-synchronized**, not time-synchronized. A bucket closes when cumulative trade volume reaches a threshold (default 10.0 units). The imbalance within each bucket (|buy_vol - sell_vol| / total_vol) measures informed trading. VPIN = mean imbalance across the last 10 buckets. Higher VPIN = more toxic order flow = higher adverse selection risk.

### Trade-flow Toxicity

Computed over a trailing 60s window: (aggressive_buy_vol - aggressive_sell_vol) / total_vol. Range [-1, +1]. Positive = aggressive buying pressure, negative = aggressive selling pressure. This is the signal proprietary trading firms use to detect informed flow before price moves.

### OBI (Order Book Imbalance)

(bid_depth - ask_depth) / (bid_depth + ask_depth) across the top of book. Range [-1, +1]. Positive = more bid depth (buy pressure), negative = more ask depth (sell pressure).

## Stack

Python 3.12 · FastAPI · asyncio · aiohttp · Chart.js · vanilla JS · GitHub Pages · Docker

## Deploy

- **Frontend:** GitHub Pages at `https://businessmansince2005.github.io/orderflow-live/`
- **Backend:** Docker image deployable to OCI, Railway, or any Python host

## License

MIT
