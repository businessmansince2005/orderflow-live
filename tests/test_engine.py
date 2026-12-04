"""Unit tests for the order book engine."""

import sys
import os
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from src.engine import OrderBook, OrderBookSnapshot


def test_basic_bid_ask_snapshot() -> None:
    book = OrderBook("TESTUSDT")
    book.apply_delta("bid", 100.0, 2.0)
    book.apply_delta("ask", 101.0, 2.0)
    snap = book.snapshot()

    assert snap.best_bid == 100.0
    assert snap.best_ask == 101.0
    assert snap.spread == 1.0
    assert snap.mid_price == 100.5
    assert snap.spread_bps is not None and snap.spread_bps > 0
    assert snap.obi_l5 == 0.0  # equal depths
    assert snap.obi_l20 == 0.0


def test_obi_l5_buy_pressure() -> None:
    book = OrderBook("TESTUSDT")
    book.apply_delta("bid", 100.0, 10.0)
    book.apply_delta("ask", 101.0, 2.0)
    snap = book.snapshot()

    assert snap.obi_l5 is not None
    assert snap.obi_l5 > 0  # more bid depth than ask depth


def test_obi_l5_sell_pressure() -> None:
    book = OrderBook("TESTUSDT")
    book.apply_delta("bid", 100.0, 2.0)
    book.apply_delta("ask", 101.0, 10.0)
    snap = book.snapshot()

    assert snap.obi_l5 is not None
    assert snap.obi_l5 < 0  # more ask depth than bid depth


def test_obi_l20_with_multiple_levels() -> None:
    book = OrderBook("TESTUSDT")
    # Add 5 bid levels and 5 ask levels
    for i in range(5):
        book.apply_delta("bid", 100.0 - i * 0.5, 2.0)
        book.apply_delta("ask", 101.0 + i * 0.5, 1.0)
    snap = book.snapshot()

    assert snap.obi_l5 is not None
    assert snap.obi_l5 > 0  # more total bid volume at top 5
    assert snap.obi_l20 == snap.obi_l5  # same since we only have 5 levels each


def test_obi_formula() -> None:
    """Verify OBI = (V_bid - V_ask) / (V_bid + V_ask)."""
    book = OrderBook("TESTUSDT")
    book.apply_delta("bid", 100.0, 6.0)
    book.apply_delta("ask", 101.0, 4.0)
    snap = book.snapshot()

    # (6 - 4) / (6 + 4) = 2/10 = 0.2
    assert snap.obi_l5 is not None
    assert abs(snap.obi_l5 - 0.2) < 0.001


def test_level_removal() -> None:
    book = OrderBook("TESTUSDT")
    book.apply_delta("bid", 100.0, 1.5)
    assert book.best_bid == 100.0

    # Remove the level (size=0)
    book.apply_delta("bid", 100.0, 0.0)
    assert book.best_bid is None


def test_multiple_levels_best_bid() -> None:
    book = OrderBook("TESTUSDT")
    book.apply_delta("bid", 99.0, 1.0)
    book.apply_delta("bid", 100.0, 1.0)
    book.apply_delta("bid", 101.0, 1.0)
    assert book.best_bid == 101.0  # highest bid wins

    book.apply_delta("ask", 102.0, 1.0)
    book.apply_delta("ask", 103.0, 1.0)
    assert book.best_ask == 102.0  # lowest ask wins


def test_vpin_not_enough_data() -> None:
    book = OrderBook("TESTUSDT", vpin_volume_bucket=10.0)
    assert book.compute_vpin(num_buckets=10) is None


def test_vpin_volume_synchronized_buckets() -> None:
    """VPIN bucket closes when cumulative volume reaches threshold."""
    book = OrderBook("TESTUSDT", vpin_volume_bucket=10.0)

    # Add trades that cross the 10.0 volume threshold
    book.add_trade(100.0, 6.0, "buy")   # bucket: 6.0 vol
    book.add_trade(100.0, 4.0, "buy")   # bucket: 10.0 vol -> close, imbalance=1.0
    book.add_trade(100.0, 6.0, "sell")  # bucket: 6.0 vol
    book.add_trade(100.0, 4.0, "sell")  # bucket: 10.0 vol -> close, imbalance=1.0

    vpin = book.compute_vpin(num_buckets=2)
    assert vpin is not None
    assert vpin == 1.0  # both buckets fully imbalanced


def test_vpin_mixed_buckets() -> None:
    """VPIN with mixed buy/sell buckets gives fractional imbalance."""
    book = OrderBook("TESTUSDT", vpin_volume_bucket=10.0)

    # Bucket 1: 6 buy + 4 sell = 10 vol, imbalance = 0.2
    book.add_trade(100.0, 6.0, "buy")
    book.add_trade(100.0, 4.0, "sell")
    # Bucket 2: 5 buy + 5 sell = 10 vol, imbalance = 0.0
    book.add_trade(100.0, 5.0, "buy")
    book.add_trade(100.0, 5.0, "sell")

    vpin = book.compute_vpin(num_buckets=2)
    assert vpin is not None
    assert abs(vpin - 0.1) < 0.001  # mean of 0.2 and 0.0


def test_toxicity_buy_pressure() -> None:
    book = OrderBook("TESTUSDT")
    now = time.time()
    # Manually inject recent trades
    book._trades.append({"timestamp": now, "price": 100.0, "size": 10.0, "side": "buy"})
    book._trades.append({"timestamp": now, "price": 100.0, "size": 2.0, "side": "sell"})

    tox = book.compute_toxicity(window_s=60.0)
    assert tox is not None
    assert tox > 0  # net buying pressure
    assert abs(tox - 0.667) < 0.01  # (10-2)/(10+2) = 0.667


def test_toxicity_sell_pressure() -> None:
    book = OrderBook("TESTUSDT")
    now = time.time()
    book._trades.append({"timestamp": now, "price": 100.0, "size": 2.0, "side": "buy"})
    book._trades.append({"timestamp": now, "price": 100.0, "size": 10.0, "side": "sell"})

    tox = book.compute_toxicity(window_s=60.0)
    assert tox is not None
    assert tox < 0  # net selling pressure


def test_toxicity_no_trades() -> None:
    book = OrderBook("TESTUSDT")
    assert book.compute_toxicity(window_s=60.0) is None


def test_trade_intensity() -> None:
    book = OrderBook("TESTUSDT")
    now = time.time()
    for _ in range(30):
        book._trades.append({"timestamp": now, "price": 100.0, "size": 1.0, "side": "buy"})

    intensity = book.compute_trade_intensity(window_s=60.0)
    assert intensity == 0.5  # 30 trades / 60 seconds


def test_net_aggressive_flow_10s() -> None:
    book = OrderBook("TESTUSDT")
    now = time.time()
    # Add trades within 10s window
    book._trades.append({"timestamp": now, "price": 100.0, "size": 5.0, "side": "buy"})
    book._trades.append({"timestamp": now, "price": 100.0, "size": 2.0, "side": "sell"})
    # Add trade outside 10s window
    book._trades.append({"timestamp": now - 20.0, "price": 100.0, "size": 100.0, "side": "buy"})

    snap = book.snapshot()
    assert snap.net_aggressive_flow_10s == 3.0  # 5 - 2 = 3 (only trades within 10s)


def test_snapshot_includes_all_fields() -> None:
    book = OrderBook("TESTUSDT")
    book.apply_delta("bid", 100.0, 5.0)
    book.apply_delta("ask", 101.0, 5.0)
    snap = book.snapshot(feed_latency_ms=12.5)

    assert snap.feed_latency_ms == 12.5
    assert snap.vpin is None  # no volume-synchronized buckets yet
    assert snap.toxicity is None  # no trades
    assert snap.trade_intensity == 0.0
    assert snap.net_aggressive_flow_10s == 0.0
    assert snap.spread_bps is not None


if __name__ == "__main__":
    test_basic_bid_ask_snapshot()
    test_obi_l5_buy_pressure()
    test_obi_l5_sell_pressure()
    test_obi_l20_with_multiple_levels()
    test_obi_formula()
    test_level_removal()
    test_multiple_levels_best_bid()
    test_vpin_not_enough_data()
    test_vpin_volume_synchronized_buckets()
    test_vpin_mixed_buckets()
    test_toxicity_buy_pressure()
    test_toxicity_sell_pressure()
    test_toxicity_no_trades()
    test_trade_intensity()
    test_net_aggressive_flow_10s()
    test_snapshot_includes_all_fields()
    print("All engine tests passed")
