"""FastAPI backend for orderflow-live.

Serves:
- REST:  GET /metrics/{symbol}  — latest order book snapshot
- REST:  GET /metrics          — all symbols
- REST:  GET /health           — health check
- WebSocket: WS /ws            — real-time snapshot broadcast
- WebSocket: WS /ws/{symbol}   — per-symbol real-time feed

Run:  uvicorn src.api:app --reload --host 0.0.0.0 --port 8000
"""

from __future__ import annotations

import asyncio
import json
from typing import Any

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from src.engine import engine

app = FastAPI(title="orderflow-live", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Connected WebSocket clients
_clients: set[WebSocket] = set()
_symbol_clients: dict[str, set[WebSocket]] = {}


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok", "symbols": ",".join(sorted(engine.books.keys())) or "none"}


@app.get("/metrics")
async def metrics_all() -> dict[str, Any]:
    return engine.all_snapshots()


@app.get("/metrics/{symbol}")
async def metrics_symbol(symbol: str) -> dict[str, Any] | JSONResponse:
    snap = engine.snapshot(symbol.upper())
    if snap is None:
        return JSONResponse(status_code=404, content={"error": f"no data for {symbol}"})
    return snap.to_dict()


@app.websocket("/ws")
async def ws_all(websocket: WebSocket) -> None:
    await websocket.accept()
    _clients.add(websocket)
    try:
        while True:
            await asyncio.sleep(1)
            data = json.dumps(
                {
                    "type": "snapshot_all",
                    "data": engine.all_snapshots(),
                    "timestamp": __import__("time").time(),
                }
            )
            # Broadcast to all clients
            dead = set()
            for client in _clients:
                try:
                    await client.send_text(data)
                except Exception:
                    dead.add(client)
            _clients.difference_update(dead)
    except WebSocketDisconnect:
        pass
    finally:
        _clients.discard(websocket)


@app.websocket("/ws/{symbol}")
async def ws_symbol(websocket: WebSocket, symbol: str) -> None:
    await websocket.accept()
    sym = symbol.upper()
    _symbol_clients.setdefault(sym, set()).add(websocket)
    try:
        while True:
            await asyncio.sleep(1)
            snap = engine.snapshot(sym)
            if snap is None:
                continue
            data = json.dumps(
                {
                    "type": "snapshot",
                    "symbol": sym,
                    "data": snap.to_dict(),
                    "timestamp": __import__("time").time(),
                }
            )
            dead = set()
            for client in _symbol_clients.get(sym, set()):
                try:
                    await client.send_text(data)
                except Exception:
                    dead.add(client)
            _symbol_clients[sym].difference_update(dead)
    except WebSocketDisconnect:
        pass
    finally:
        _symbol_clients.get(sym, set()).discard(websocket)
