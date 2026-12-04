# orderflow-live

Real-time cryptocurrency order flow and market microstructure analyzer. Connects to live Binance WebSocket feeds (with Coinbase fallback and deterministic replay), reconstructs the Level 2 order book, computes Order Book Imbalance (OBI), Volume-Synchronized Probability of Informed Trading (VPIN), trade-flow toxicity, spread, mid-price, and trade intensity — all in real time with a live trading-terminal dashboard.

## Why this exists

Most junior resumes show wrapper apps, naive PyTorch scripts, or simulated backtests. This is **production-grade market infrastructure**: real WebSocket ingestion with cascading fallback, real-time order book reconstruction, microstructure signal computation, and a live dashboard. Built to match what Talos, Geneva Trading, and proprietary trading firms actually hire for — low-latency systems, market data processing, and real-time analytics.

## What it measures (in real time)

| Metric | Description | Range |
|--------|-------------|-------|
| L5 OBI | Order Book Imbalance at top 5 levels: (V_bid − V_ask) / (V_bid + V_ask) | [-1, +1] |
| L20 OBI | Order Book Imbalance at top 20 levels | [-1, +1] |
| Spread | Best bid-ask spread (basis points) | bps |
| Mid Price | Real-time midpoint of best bid/ask | USD |
| VPIN | Volume-Synchronized Probability of Informed Trading | [0, 1] |
| Toxicity | Aggressive buy/sell flow imbalance | [-1, +1] |
| Net Flow 10s | Rolling 10s (Buy Vol − Sell Vol) | asset units |
| Trade Intensity | Trades per second over trailing 60s | trades/s |
| Feed Latency | Time since last WebSocket tick | ms |

## Cascading WebSocket Connector (geo-block & sandbox resilient)

The frontend attempts connections in order:

1. **Primary:** `wss://data-stream.binance.vision/ws/{symbol}@depth20@100ms` + `@aggTrade`
   - Avoids standard `stream.binance.com` regional blocks
2. **Secondary:** `wss://ws-feed.exchange.coinbase.com` (BTC-USD `level2_batch` / `matches`)
   - Fallback if Binance is blocked
3. **Replay Mode:** Embedded deterministic 60-second L2 orderbook + trade tape
   - Auto-activates within 2.5s if both WebSockets are blocked (corporate firewalls, sandboxes)
   - `[LIVE FEED]` vs `[REPLAY DEMO]` status badge with manual toggle

## Architecture

```
┌─────────────────────────────────────────────────────────────┐
│  Cascading WebSocket Connector                              │
│  1. Binance Vision (primary)                                │
│  2. Coinbase Exchange (secondary)                           │
│  3. Deterministic Replay (fallback within 2.5s)             │
└──────────────────────┬──────────────────────────────────────┘
                       │ real-time L2 depth + trades
┌──────────────────────▼──────────────────────────────────────┐
│  Dashboard (GitHub Pages, client-side WebSocket)            │
│  • Order book L2 reconstruction in browser                  │
│  • L5 OBI / L20 OBI / VPIN / toxicity / net flow / latency  │
│  • Chart.js: mid price, OBI curves, flow/latency            │
│  • Symbol selector, manual live/replay toggle               │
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

Connects directly to Binance Vision WebSocket from your browser. Falls back to Coinbase, then to deterministic replay if both are blocked. No backend, no API key, no signup required.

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

### OBI Formula

**Order Book Imbalance** at depth N:
```
OBI = (V_bid − V_ask) / (V_bid + V_ask)
```

Where V_bid is the cumulative bid volume at the top N levels and V_ask is the cumulative ask volume at the top N levels. Range [-1, +1]: positive = buy pressure, negative = sell pressure.

### VPIN (Volume-Synchronized Probability of Informed Trading)

VPIN buckets are **volume-synchronized**, not time-synchronized. A bucket closes when cumulative trade volume reaches a threshold. The imbalance within each bucket measures informed trading. VPIN = mean imbalance across the last 10 buckets. Higher VPIN = more toxic order flow = higher adverse selection risk.

### Trade-flow Toxicity

Computed over a trailing 60s window: (aggressive_buy_vol − aggressive_sell_vol) / total_vol. Range [-1, +1].

### Net Aggressive Flow (10s)

Rolling sum of (buy_vol − sell_vol) over the trailing 10 seconds. Shows immediate directional pressure.

## Stack

Python 3.12 · FastAPI · asyncio · aiohttp · Chart.js · vanilla JS · GitHub Pages · Docker

## Deploy

- **Frontend:** GitHub Pages at `https://businessmansince2005.github.io/orderflow-live/`
- **Backend:** Docker image deployable to OCI, Railway, or any Python host

## License

MIT
