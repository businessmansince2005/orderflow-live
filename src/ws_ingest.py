"""Real WebSocket ingestion client for exchange market data.

Connects to Binance and Coinbase public WebSocket streams, receives
real-time L2 order book updates and trade data, and feeds them into the
order book engine.

No API keys required for public market data streams.
"""

from __future__ import annotations

import asyncio
import json
import logging
from typing import Any

import aiohttp

from src.engine import engine

logger = logging.getLogger(__name__)


class BinanceIngest:
    """Binance combined stream: bookTicker + depth@100ms + aggTrade."""

    BASE_URL = "wss://stream.binance.com:9443/ws"

    def __init__(self, symbols: list[str]) -> None:
        self.symbols = [s.lower() for s in symbols]
        self._session: aiohttp.ClientSession | None = None
        self._ws: aiohttp.ClientWebSocketResponse | None = None
        self._running = False

    async def start(self) -> None:
        self._session = aiohttp.ClientSession()
        streams = "/".join(
            [f"{sym}@depth@100ms" for sym in self.symbols]
            + [f"{sym}@aggTrade" for sym in self.symbols]
        )
        url = f"{self.BASE_URL}/{streams}"
        logger.info("Connecting to Binance: %s", url)
        self._ws = await self._session.ws_connect(url, heartbeat=30)
        self._running = True

    async def run(self) -> None:
        if self._ws is None:
            await self.start()
        assert self._ws is not None
        async for msg in self._ws:
            if not self._running:
                break
            if msg.type == aiohttp.WSMsgType.TEXT:
                try:
                    data = json.loads(msg.data)
                    self._handle_message(data)
                except (json.JSONDecodeError, KeyError) as exc:
                    logger.warning("Failed to parse message: %s", exc)
            elif msg.type == aiohttp.WSMsgType.ERROR:
                logger.error("WebSocket error: %s", self._ws.exception())
                break

    def _handle_message(self, data: dict[str, Any]) -> None:
        stream = data.get("stream", "")
        payload = data.get("data", {})

        if "@depth@" in stream:
            self._handle_depth(payload)
        elif "@aggTrade" in stream:
            self._handle_trade(payload)

    def _handle_depth(self, data: dict[str, Any]) -> None:
        symbol = data.get("s", "").upper()
        if not symbol:
            return
        book = engine.get_or_create(symbol)

        # Binance depth stream: first message is snapshot, subsequent are deltas
        if "U" in data:  # delta update
            for bid in data.get("b", []):
                book.apply_delta("bid", float(bid[0]), float(bid[1]))
            for ask in data.get("a", []):
                book.apply_delta("ask", float(ask[0]), float(ask[1]))
        else:  # snapshot
            bids = [(float(b[0]), float(b[1])) for b in data.get("bids", [])]
            asks = [(float(a[0]), float(a[1])) for a in data.get("asks", [])]
            book.apply_snapshot(bids, asks)

    def _handle_trade(self, data: dict[str, Any]) -> None:
        symbol = data.get("s", "").upper()
        if not symbol:
            return
        book = engine.get_or_create(symbol)
        price = float(data.get("p", 0))
        size = float(data.get("q", 0))
        # Binance: m=true means buyer is maker (aggressive seller), m=false means aggressive buyer
        side = "sell" if data.get("m", False) else "buy"
        book.add_trade(price, size, side)

    async def stop(self) -> None:
        self._running = False
        if self._ws:
            await self._ws.close()
        if self._session:
            await self._session.close()


class CoinbaseIngest:
    """Coinbase Advanced Trade WebSocket: level2 channel + matches channel."""

    BASE_URL = "wss://advanced-trade-ws.coinbase.com"

    def __init__(self, symbols: list[str]) -> None:
        self.symbols = symbols
        self._session: aiohttp.ClientSession | None = None
        self._ws: aiohttp.ClientWebSocketResponse | None = None
        self._running = False

    async def start(self) -> None:
        self._session = aiohttp.ClientSession()
        self._ws = await self._session.ws_connect(self.BASE_URL, heartbeat=30)
        # Subscribe to level2 and matches for each symbol
        for symbol in self.symbols:
            subscribe = {
                "type": "subscribe",
                "product_ids": [symbol],
                "channel": "level2",
            }
            await self._ws.send_json(subscribe)
            subscribe_match = {
                "type": "subscribe",
                "product_ids": [symbol],
                "channel": "matches",
            }
            await self._ws.send_json(subscribe_match)
        self._running = True

    async def run(self) -> None:
        if self._ws is None:
            await self.start()
        assert self._ws is not None
        async for msg in self._ws:
            if not self._running:
                break
            if msg.type == aiohttp.WSMsgType.TEXT:
                try:
                    data = json.loads(msg.data)
                    self._handle_message(data)
                except (json.JSONDecodeError, KeyError) as exc:
                    logger.warning("Failed to parse message: %s", exc)
            elif msg.type == aiohttp.WSMsgType.ERROR:
                logger.error("WebSocket error: %s", self._ws.exception())
                break

    def _handle_message(self, data: dict[str, Any]) -> None:
        channel = data.get("channel", "")
        events = data.get("events", [])

        for event in events:
            if channel == "level2":
                self._handle_level2(event)
            elif channel == "matches":
                self._handle_match(event)

    def _handle_level2(self, event: dict[str, Any]) -> None:
        symbol = event.get("product_id", "").upper()
        if not symbol:
            return
        book = engine.get_or_create(symbol)

        # Coinbase level2 events have updates with side, price_level, new_size
        for update in event.get("updates", []):
            side = update.get("side", "")
            price = float(update.get("price_level", 0))
            size = float(update.get("new_size", 0))
            book.apply_delta(side, price, size)

    def _handle_match(self, event: dict[str, Any]) -> None:
        symbol = event.get("product_id", "").upper()
        if not symbol:
            return
        book = engine.get_or_create(symbol)
        price = float(event.get("price", 0))
        size = float(event.get("size", 0))
        side = event.get("side", "buy")
        book.add_trade(price, size, side)

    async def stop(self) -> None:
        self._running = False
        if self._ws:
            await self._ws.close()
        if self._session:
            await self._session.close()


async def run_binance(symbols: list[str]) -> None:
    client = BinanceIngest(symbols)
    try:
        await client.run()
    finally:
        await client.stop()


async def run_coinbase(symbols: list[str]) -> None:
    client = CoinbaseIngest(symbols)
    try:
        await client.run()
    finally:
        await client.stop()


if __name__ == "__main__":
    import sys

    symbols = sys.argv[1:] if len(sys.argv) > 1 else ["BTCUSDT"]
    logging.basicConfig(level=logging.INFO)
    asyncio.run(run_binance(symbols))
