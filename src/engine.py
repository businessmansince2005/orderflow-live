"""Real-time order book engine.

Reconstructs L2 order books from exchange WebSocket delta updates and computes
microstructure signals: OBI, VPIN (volume-synchronized), spread, mid-price,
trade-flow toxicity, and trade intensity.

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
    feed_latency_ms: float | None
    best_bid: float | None
    best_ask: float | None
    spread: float | None
    mid_price: float | None
    spread_bps: float | None
    obi_l5: float | None  # Order Book Imbalance at top 5 levels [-1, 1]
    obi_l20: float | None  # Order Book Imbalance at top 20 levels [-1, 1]
    vpin: float | None  # Volume-Synchronized Probability of Informed Trading [0, 1]
    toxicity: float | None  # Trade-flow toxicity score [-1, 1]
    net_aggressive_flow_10s: float | None  # Rolling 10s (Buy Vol − Sell Vol)
    trade_intensity: float  # trades per second
    bid_depth: float
    ask_depth: float
    bid_levels: int
    ask_levels: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "symbol": self.symbol,
            "timestamp": self.timestamp,
            "feed_latency_ms": self.feed_latency_ms,
            "best_bid": self.best_bid,
            "best_ask": self.best_ask,
            "spread": self.spread,
            "mid_price": self.mid_price,
            "spread_bps": self.spread_bps,
            "obi_l5": self.obi_l5,
            "obi_l20": self.obi_l20,
            "vpin": self.vpin,
            "toxicity": self.toxicity,
            "net_aggressive_flow_10s": self.net_aggressive_flow_10s,
            "trade_intensity": self.trade_intensity,
            "bid_depth": self.bid_depth,
            "ask_depth": self.ask_depth,
            "bid_levels": self.bid_levels,
            "ask_levels": self.ask_levels,
        }


class OrderBook:
    """L2 order book for a single symbol.

    Maintains bid and ask price levels using heaps for efficient
    best-bid/best-ask retrieval. Processes delta updates from exchanges.
    Computes VPIN via volume-synchronized buckets and trade-flow toxicity.
    """

    def __init__(self, symbol: str, max_levels: int = 50, vpin_volume_bucket: float = 10.0) -> None:
        self.symbol = symbol
        self.max_levels = max_levels
        self.vpin_volume_bucket = vpin_volume_bucket  # volume threshold per VPIN bucket

        # Bids: max-heap (store negative price), keyed by price
        self._bids: dict[float, float] = {}  # price -> size
        self._bid_heap: list[float] = []  # negative prices for max-heap
        # Asks: min-heap, keyed by price
        self._asks: dict[float, float] = {}
        self._ask_heap: list[float] = []
        self.last_update_id: int | None = None

        # Trade buffer: list of {timestamp, price, size, side}
        self._trades: deque[dict[str, Any]] = deque(maxlen=5000)

        # VPIN state: volume-synchronized buckets
        self._vpin_buckets: list[dict[str, float]] = []  # completed buckets
        self._current_bucket_buy_vol = 0.0
        self._current_bucket_sell_vol = 0.0
        self._current_bucket_volume = 0.0

        # Trade-flow toxicity tracking
        self._aggressive_buy_vol = 0.0
        self._aggressive_sell_vol = 0.0
        self._last_trade_time: float | None = None
        self._trade_count_last_60s = 0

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

    # ------------------------------------------------------------------ trades & VPIN

    def _top_n_depth(self, side: str, n: int) -> float:
        """Sum of sizes at the top N price levels for a given side."""
        if side == "bid":
            levels = sorted(
                [(p, s) for p, s in self._bids.items() if s > 0],
                key=lambda x: -x[0],
            )[:n]
        else:
            levels = sorted(
                [(p, s) for p, s in self._asks.items() if s > 0],
                key=lambda x: x[0],
            )[:n]
        return sum(s for _, s in levels)

    def obi_at_depth(self, n: int) -> float | None:
        """Order Book Imbalance at top N levels: (V_bid - V_ask) / (V_bid + V_ask)."""
        bid_vol = self._top_n_depth("bid", n)
        ask_vol = self._top_n_depth("ask", n)
        total = bid_vol + ask_vol
        if total == 0:
            return None
        return round((bid_vol - ask_vol) / total, 4)

    def add_trade(self, price: float, size: float, side: str) -> None:
        """Record a trade for VPIN / trade-flow / toxicity analysis.

        VPIN uses volume-synchronized buckets: a bucket closes when cumulative
        volume reaches vpin_volume_bucket, then we compute buy/sell imbalance
        within that bucket.
        """

        now = time.time()
        self._trades.append(
            {
                "timestamp": now,
                "price": price,
                "size": size,
                "side": side,
            }
        )

        # Track aggressive flow for toxicity
        # Binance: m=true means buyer is maker (aggressive seller), m=false means aggressive buyer
        if side == "buy":
            self._aggressive_buy_vol += size
        else:
            self._aggressive_sell_vol += size

        self._last_trade_time = now
        self._trade_count_last_60s += 1

        # Volume-synchronized VPIN bucket accumulation
        self._current_bucket_volume += size
        if side == "buy":
            self._current_bucket_buy_vol += size
        else:
            self._current_bucket_sell_vol += size

        if self._current_bucket_volume >= self.vpin_volume_bucket:
            total_vol = self._current_bucket_buy_vol + self._current_bucket_sell_vol
            imbalance = (
                abs(self._current_bucket_buy_vol - self._current_bucket_sell_vol)
                / total_vol
                if total_vol > 0
                else 0.0
            )
            self._vpin_buckets.append(
                {
                    "imbalance": imbalance,
                    "buy_vol": self._current_bucket_buy_vol,
                    "sell_vol": self._current_bucket_sell_vol,
                    "total_vol": total_vol,
                    "timestamp": now,
                }
            )
            # Keep only last 50 buckets
            if len(self._vpin_buckets) > 50:
                self._vpin_buckets.pop(0)
            # Reset bucket
            self._current_bucket_buy_vol = 0.0
            self._current_bucket_sell_vol = 0.0
            self._current_bucket_volume = 0.0

    def compute_vpin(self, num_buckets: int = 10) -> float | None:
        """Volume-Synchronized Probability of Informed Trading.

        Computes the mean buy/sell imbalance across the last N completed
        volume-synchronized buckets. Returns a value in [0, 1] where higher
        = more informed trading / toxicity.
        """

        if len(self._vpin_buckets) < num_buckets:
            # Also check current partial bucket
            if len(self._vpin_buckets) == 0 and self._current_bucket_volume > 0:
                total_vol = (
                    self._current_bucket_buy_vol + self._current_bucket_sell_vol
                )
                if total_vol > 0:
                    return round(
                        abs(self._current_bucket_buy_vol - self._current_bucket_sell_vol)
                        / total_vol,
                        4,
                    )
            return None

        recent = self._vpin_buckets[-num_buckets:]
        mean_imbalance = sum(b["imbalance"] for b in recent) / len(recent)
        return round(mean_imbalance, 4)

    def compute_toxicity(self, window_s: float = 60.0) -> float | None:
        """Trade-flow toxicity score.

        Measures the imbalance between aggressive buy and sell volume over
        the trailing window. Returns [-1, 1]: positive = aggressive buying
        pressure, negative = aggressive selling pressure.
        """

        now = time.time()
        # Filter trades within window
        recent_trades = [
            t
            for t in self._trades
            if now - t["timestamp"] <= window_s
        ]

        if not recent_trades:
            return None

        buy_vol = sum(t["size"] for t in recent_trades if t["side"] == "buy")
        sell_vol = sum(t["size"] for t in recent_trades if t["side"] == "sell")
        total_vol = buy_vol + sell_vol

        if total_vol == 0:
            return 0.0

        return round((buy_vol - sell_vol) / total_vol, 4)

    def compute_trade_intensity(self, window_s: float = 60.0) -> float:
        """Trades per second over the trailing window."""

        now = time.time()
        recent = [
            t
            for t in self._trades
            if now - t["timestamp"] <= window_s
        ]
        if window_s <= 0:
            return 0.0
        return round(len(recent) / window_s, 2)

    # ------------------------------------------------------------------ snapshot

    def snapshot(self, feed_latency_ms: float | None = None) -> OrderBookSnapshot:
        """Produce a microstructure snapshot with all computed signals."""

        bid = self.best_bid
        ask = self.best_ask

        spread = None
        mid = None
        spread_bps = None

        if bid is not None and ask is not None:
            spread = ask - bid
            mid = (bid + ask) / 2.0
            spread_bps = (spread / mid) * 10000.0

        obi_l5 = self.obi_at_depth(5)
        obi_l20 = self.obi_at_depth(20)

        vpin = self.compute_vpin()
        toxicity = self.compute_toxicity()

        # Rolling 10s Net Aggressive Flow (Buy Vol − Sell Vol)
        now = time.time()
        recent_trades = [
            t
            for t in self._trades
            if now - t["timestamp"] <= 10.0
        ]
        buy_vol_10s = sum(t["size"] for t in recent_trades if t["side"] == "buy")
        sell_vol_10s = sum(t["size"] for t in recent_trades if t["side"] == "sell")
        net_aggressive_flow_10s = round(buy_vol_10s - sell_vol_10s, 4)

        trade_intensity = self.compute_trade_intensity()

        return OrderBookSnapshot(
            symbol=self.symbol,
            timestamp=time.time(),
            feed_latency_ms=feed_latency_ms,
            best_bid=bid,
            best_ask=ask,
            spread=round(spread, 6) if spread is not None else None,
            mid_price=round(mid, 6) if mid is not None else None,
            spread_bps=round(spread_bps, 4) if spread_bps is not None else None,
            obi_l5=obi_l5,
            obi_l20=obi_l20,
            vpin=vpin,
            toxicity=toxicity,
            net_aggressive_flow_10s=net_aggressive_flow_10s,
            trade_intensity=trade_intensity,
            bid_depth=round(self.bid_depth, 6),
            ask_depth=round(self.ask_depth, 6),
            bid_levels=self.bid_levels,
            ask_levels=self.ask_levels,
        )


class MicrostructureEngine:
    """Manages multiple order books and computes aggregate signals."""

    def __init__(self) -> None:
        self.books: dict[str, OrderBook] = {}

    def get_or_create(self, symbol: str) -> OrderBook:
        if symbol not in self.books:
            self.books[symbol] = OrderBook(symbol)
        return self.books[symbol]

    def snapshot(self, symbol: str, feed_latency_ms: float | None = None) -> OrderBookSnapshot | None:
        book = self.books.get(symbol)
        if book is None:
            return None
        return book.snapshot(feed_latency_ms=feed_latency_ms)

    def all_snapshots(self, feed_latencies: dict[str, float] | None = None) -> dict[str, dict[str, Any]]:
        result = {}
        for sym, book in self.books.items():
            latency = feed_latencies.get(sym) if feed_latencies else None
            result[sym] = book.snapshot(feed_latency_ms=latency).to_dict()
        return result


# Global engine instance
engine = MicrostructureEngine()
