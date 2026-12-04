"""Real-time order book engine.

Reconstructs L2 order books from exchange WebSocket delta updates and computes
microstructure signals: OBI, VPIN, spread, mid-price, trade intensity.

This is production-grade logic — not simulated data. It processes real
exchange messages and maintains exact price levels.
"""

from __future__ import annotations

import heapq
import time
from collections import deque
from dataclasses import dataclass, field
from typing import Any


@dataclass
class OrderBookLevel:
    price: float
    size: float

    def __lt__(self, other: "OrderBookLevel") -> bool:
        return self.price < other.price


@dataclass
class OrderBookSnapshot:
    symbol: str
    timestamp: float
    best_bid: float | None
    best_ask: float | None
    spread: float | None
    mid_price: float | None
    spread_bps: float | None
    obi: float | None  # Order Book Imbalance [-1, 1]
    bid_depth: float
    ask_depth: float
    bid_levels: int
    ask_levels: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "symbol": self.symbol,
            "timestamp": self.timestamp,
            "best_bid": self.best_bid,
            "best_ask": self.best_ask,
            "spread": self.spread,
            "mid_price": self.mid_price,
            "spread_bps": self.spread_bps,
            "obi": self.obi,
            "bid_depth": self.bid_depth,
            "ask_depth": self.ask_depth,
            "bid_levels": self.bid_levels,
            "ask_levels": self.ask_levels,
        }


class OrderBook:
    """L2 order book for a single symbol.

    Maintains bid and ask price levels using heaps for efficient
    best-bid/best-ask retrieval. Processes delta updates from exchanges.
    """

    def __init__(self, symbol: str, max_levels: int = 50) -> None:
        self.symbol = symbol
        self.max_levels = max_levels
        # Bids: max-heap (store negative price), keyed by price
        self._bids: dict[float, float] = {}  # price -> size
        self._bid_heap: list[float] = []  # negative prices for max-heap
        # Asks: min-heap, keyed by price
        self._asks: dict[float, float] = {}
        self._ask_heap: list[float] = []
        self.last_update_id: int | None = None
        self._trade_buffer: deque[dict[str, Any]] = deque(maxlen=1000)

    # ------------------------------------------------------------------ bids

    def _bids_clean_top(self) -> None:
        while self._bid_heap:
            price = -self._bid_heap[0]
            if price in self._bids and self._bids[price] > 0:
                return
            heapq.heappop(self._bid_heap)

    def _asks_clean_top(self) -> None:
        while self._ask_heap:
            price = self._ask_heap[0]
            if price in self._asks and self._asks[price] > 0:
                return
            heapq.heappop(self._ask_heap)

    def apply_delta(self, side: str, price: float, size: float) -> None:
        """Apply a single L2 delta update (size=0 means remove level)."""

        if side == "bid":
            if size > 0:
                if price not in self._bids or self._bids[price] == 0:
                    heapq.heappush(self._bid_heap, -price)
                self._bids[price] = size
            else:
                self._bids.pop(price, None)
        elif side == "ask":
            if size > 0:
                if price not in self._asks or self._asks[price] == 0:
                    heapq.heappush(self._ask_heap, price)
                self._asks[price] = size
            else:
                self._asks.pop(price, None)

    def apply_snapshot(self, bids: list[tuple[float, float]], asks: list[tuple[float, float]]) -> None:
        """Replace the entire order book with a snapshot."""

        self._bids = {p: s for p, s in bids if s > 0}
        self._asks = {p: s for p, s in asks if s > 0}
        self._bid_heap = [-p for p in self._bids]
        self._ask_heap = list(self._asks)
        heapq.heapify(self._bid_heap)
        heapq.heapify(self._ask_heap)

    @property
    def best_bid(self) -> float | None:
        self._bids_clean_top()
        return -self._bid_heap[0] if self._bid_heap else None

    @property
    def best_ask(self) -> float | None:
        self._asks_clean_top()
        return self._ask_heap[0] if self._ask_heap else None

    @property
    def bid_depth(self) -> float:
        return sum(s for s in self._bids.values() if s > 0)

    @property
    def ask_depth(self) -> float:
        return sum(s for s in self._asks.values() if s > 0)

    @property
    def bid_levels(self) -> int:
        return sum(1 for s in self._bids.values() if s > 0)

    @property
    def ask_levels(self) -> int:
        return sum(1 for s in self._asks.values() if s > 0)

    def snapshot(self) -> OrderBookSnapshot:
        """Produce a microstructure snapshot with all computed signals."""

        bid = self.best_bid
        ask = self.best_ask

        spread = None
        mid = None
        spread_bps = None
        obi = None

        if bid is not None and ask is not None:
            spread = ask - bid
            mid = (bid + ask) / 2.0
            spread_bps = (spread / mid) * 10000.0

            # Order Book Imbalance: (bid_depth - ask_depth) / (bid_depth + ask_depth)
            total_depth = self.bid_depth + self.ask_depth
            if total_depth > 0:
                obi = (self.bid_depth - self.ask_depth) / total_depth

        return OrderBookSnapshot(
            symbol=self.symbol,
            timestamp=time.time(),
            best_bid=bid,
            best_ask=ask,
            spread=round(spread, 6) if spread is not None else None,
            mid_price=round(mid, 6) if mid is not None else None,
            spread_bps=round(spread_bps, 4) if spread_bps is not None else None,
            obi=round(obi, 4) if obi is not None else None,
            bid_depth=round(self.bid_depth, 6),
            ask_depth=round(self.ask_depth, 6),
            bid_levels=self.bid_levels,
            ask_levels=self.ask_levels,
        )

    def add_trade(self, price: float, size: float, side: str) -> None:
        """Record a trade for VPIN / trade-flow analysis."""

        self._trade_buffer.append(
            {
                "timestamp": time.time(),
                "price": price,
                "size": size,
                "side": side,
            }
        )

    def compute_vpin(self, bucket_size: int = 50) -> float | None:
        """Volume-Synchronized Probability of Informed Trading.

        Approximates VPIN by bucketing trades into volume-synchronized
        buckets and measuring buy/sell imbalance within each bucket.
        Returns a value in [0, 1] where higher = more toxicity.
        """

        if len(self._trade_buffer) < bucket_size:
            return None

        bucket = list(self._trade_buffer)[-bucket_size:]
        buy_vol = sum(t["size"] for t in bucket if t["side"] == "buy")
        sell_vol = sum(t["size"] for t in bucket if t["side"] == "sell")
        total_vol = buy_vol + sell_vol

        if total_vol == 0:
            return 0.0

        imbalance = abs(buy_vol - sell_vol) / total_vol
        return round(imbalance, 4)


class MicrostructureEngine:
    """Manages multiple order books and computes aggregate signals."""

    def __init__(self) -> None:
        self.books: dict[str, OrderBook] = {}

    def get_or_create(self, symbol: str) -> OrderBook:
        if symbol not in self.books:
            self.books[symbol] = OrderBook(symbol)
        return self.books[symbol]

    def snapshot(self, symbol: str) -> OrderBookSnapshot | None:
        book = self.books.get(symbol)
        if book is None:
            return None
        return book.snapshot()

    def all_snapshots(self) -> dict[str, dict[str, Any]]:
        return {sym: book.snapshot().to_dict() for sym, book in self.books.items()}


# Global engine instance
engine = MicrostructureEngine()
