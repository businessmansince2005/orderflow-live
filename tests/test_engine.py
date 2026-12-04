"""Unit tests for the order book engine."""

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
    assert snap.obi == 0.0  # equal depths


def test_obi_buy_pressure() -> None:
    book = OrderBook("TESTUSDT")
    book.apply_delta("bid", 100.0, 10.0)
    book.apply_delta("ask", 101.0, 2.0)
    snap = book.snapshot()

    assert snap.obi is not None
    assert snap.obi > 0  # more bid depth than ask depth


def test_obi_sell_pressure() -> None:
    book = OrderBook("TESTUSDT")
    book.apply_delta("bid", 100.0, 2.0)
    book.apply_delta("ask", 101.0, 10.0)
    snap = book.snapshot()

    assert snap.obi is not None
    assert snap.obi < 0  # more ask depth than bid depth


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
    book = OrderBook("TESTUSDT")
    assert book.compute_vpin(bucket_size=50) is None


if __name__ == "__main__":
    test_basic_bid_ask_snapshot()
    test_obi_buy_pressure()
    test_obi_sell_pressure()
    test_level_removal()
    test_multiple_levels_best_bid()
    test_vpin_not_enough_data()
    print("All engine tests passed")
