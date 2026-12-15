"""Paper option orders whose entry, stop-loss and target are prices of the stock."""
import asyncio
import contextlib

import pytest
from pydantic import ValidationError

import main
import stock_levels

CE, PE = "RELIANCE29DEC261300CE", "RELIANCE29DEC261300PE"


def test_direction_and_underlying():
    assert stock_levels.und_of(CE) == "RELIANCE" and stock_levels.und_of("RELIANCE") is None
    assert [stock_levels.direction(s, t) for s, t in ((CE, "LONG"), (PE, "LONG"), (CE, "SHORT"), (PE, "SHORT"))] == ["LONG", "SHORT", "SHORT", "LONG"]


def test_levels_must_be_on_the_right_side_and_fire_there():
    assert stock_levels.problem(CE, "LONG", 1300, 1280, 1340) is None
    assert "below" in stock_levels.problem(CE, "LONG", 1300, 1310, 1340)
    assert stock_levels.problem(PE, "LONG", 1300, 1320, 1260) is None
    assert "below the stock price" in stock_levels.problem(PE, "LONG", 1300, 1320, 1310)
    assert [stock_levels.breached(CE, "LONG", p, 1280, 1340) for p in (1279, 1300, 1341)] == ["SL Hit", None, "Target Hit"]
    assert [stock_levels.breached(PE, "LONG", p, 1320, 1260) for p in (1321, 1300, 1259)] == ["SL Hit", None, "Target Hit"]
    assert stock_levels.crossed(1305, 1304, "up") and not stock_levels.crossed(1303, 1304, "up") and stock_levels.crossed(1299, 1300, "down")


def test_the_request_needs_one_kind_of_levels():
    base = dict(symbol=CE, type="LONG", qty=500, entry_price=20)
    assert main.TradeRequest(**base, sl=10, tp=30).und_sl is None
    assert main.TradeRequest(**base, und_sl=1280, und_tp=1340).sl is None
    for bad in (dict(), dict(sl=10), dict(und_sl=1280)):
        with pytest.raises(ValidationError):
            main.TradeRequest(**base, **bad)


class Conn:
    def __init__(self, orders):
        self.orders, self.ran = orders, []

    async def fetch(self, q, *a):
        return self.orders

    async def fetchrow(self, q, *a):
        if q.startswith("DELETE FROM orders"):
            return {"id": a[0]}
        if "FROM portfolio" in q:
            return {"capital": 1_000_000, "used_margin": 0}
        self.ran.append((q, a))
        return {"id": 7}

    async def execute(self, q, *a):
        self.ran.append((q, a))

    @contextlib.asynccontextmanager
    async def transaction(self):
        yield


class Pool:
    def __init__(self, conn):
        self.conn = conn

    @contextlib.asynccontextmanager
    async def acquire(self):
        yield self.conn


def order(**kw):
    return {"id": 1, "symbol": CE, "type": "LONG", "qty": 500, "price": 20, "sl": 0.05, "tp": 1000, "order_type": "LIMIT", "product": "MIS",
            "price_symbol": CE, "cross_dir": "up", "source": "manual", "t1": None, "setup": None, "und_entry": 1305, "und_sl": 1280, "und_tp": 1340, **kw}


@pytest.mark.parametrize("spot,fills", [(1304, False), (1306, True), (1345, False)])
def test_a_waiting_order_enters_on_the_stock_price_at_the_option_price(monkeypatch, spot, fills):
    async def prices(symbols):
        return {s: (spot if s == "RELIANCE" else 24.0) for s in symbols}
    monkeypatch.setattr(main, "_batch_ltp", prices)
    conn = Conn([order()])
    asyncio.run(main._fill_pending_orders(Pool(conn)))
    inserted = [a for q, a in conn.ran if "INSERT INTO positions" in q]
    assert bool(inserted) is fills                 # at 1345 the stock is already past the target: the order is cancelled, not filled
    if fills:
        assert inserted[0][3] == 24.0 and inserted[0][4] == 0.05                       # bought at the option's price, premium stop parked
        assert any("und_sl" in q and a == (1280, 1340, 7) for q, a in conn.ran)


@pytest.mark.parametrize("spot,reason", [(1300, None), (1279.5, "SL Hit (stock 1,279.50)"), (1341, "Target Hit (stock 1,341.00)")])
def test_the_watcher_sells_the_option_when_the_stock_reaches_a_level(monkeypatch, spot, reason):
    closed = []

    async def close(pool, pid, price, why):
        closed.append((pid, price, why))
        return 100.0

    async def nothing(*a, **k):
        pass
    monkeypatch.setattr(main, "_close_position", close)
    monkeypatch.setattr(main, "_position_alerts", nothing)
    monkeypatch.setattr(main.notify, "notify", nothing)
    pos = {"id": 3, "symbol": CE, "type": "LONG", "entry_price": 20, "und_sl": 1280, "und_tp": 1340}
    asyncio.run(main._watch_stock_levels(None, pos, 22.0, spot))
    assert closed == ([] if reason is None else [(3, 22.0, reason)])


def test_charts_do_not_draw_the_parked_premium_levels():
    pos = [{"symbol": CE, "type": "LONG", "qty": 500, "entry_price": 20, "entry_time": main.datetime.datetime.now(main.datetime.timezone.utc),
            "sl": 0.05, "tp": 1000, "und_sl": 1280, "source": "manual"}]
    row = main.paper_trade_rows(pos, [], main.time.time(), 5)[0]
    assert row["sl"] is None and row["tp"] is None
