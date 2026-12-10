"""Risk rules (risk.py), the research note of each signal (research.py) and the Sharpe ratio of a backtest."""
import asyncio
import datetime as dt
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import cpr_backtest as cb
import research
import risk

IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
T = {"entry": 1000.0, "stop": 990.0, "target": 1020.0, "dir": 1, "entry_t": int(dt.datetime(2026, 11, 5, 10, 0, tzinfo=IST).timestamp())}
CLEAR = {"pnl": 0, "streak": 0, "taken": 0}


def rules(**kw):
    return risk.clean({**risk.DEFAULTS, **kw})


LV = {"stop": 90.0, "target": 120.0}                      # the option: bought at 100, day low 90, day high 120


def test_a_good_trade_breaks_no_rule():
    assert risk.day_broken(rules(), 1_000_000, CLEAR, "RELIANCE", {}) == [] and risk.option_broken(rules(), 1_000_000, 100.0, LV, 500) == []


def test_the_day_rules_refuse_with_their_reasons_and_zero_switches_them_off():
    day = {"pnl": -31_000, "streak": 3, "taken": 6}
    got = risk.day_broken(rules(), 1_000_000, day, "RELIANCE", {"RELIANCE": "Financial Results"})
    assert len(got) == 4 and "daily limit" in got[0] and "in a row" in got[1] and "limit is 6" in got[2] and "Financial Results" in got[3]
    off = rules(daily_loss_pct=0, loss_streak=0, max_trades=0, skip_events=False)
    assert risk.day_broken(off, 1_000_000, day, "RELIANCE", {"RELIANCE": "x"}) == []
    assert risk.day_broken(rules(), 1_000_000, CLEAR, "NIFTY", {"NIFTY": "x"}) == []                          # indices have no events


def test_the_price_rules_are_measured_on_the_option():
    assert "1.00 is under your 1.5" in risk.option_broken(rules(), 1_000_000, 100.0, {"stop": 90.0, "target": 110.0}, 500)[0]
    assert risk.option_broken(rules(), 1_000_000, 100.0, {"stop": 90.0, "target": 115.0}, 500) == []          # exactly 1.5
    assert risk.option_broken(rules(), 1_000_000, 100.0, {"stop": 90.0, "target": None}, 500) == []           # at its day high: nothing to judge
    assert "cannot be measured" in risk.option_broken(rules(), 1_000_000, 100.0, None, 500)[0]
    assert risk.option_broken(rules(risk_pct=0, min_rr=0), 1_000_000, 100.0, None, 500) == []


def test_the_size_keeps_the_loss_to_the_options_day_low_inside_the_risk_per_trade():
    assert risk.lots_for(rules(), 1_000_000, 100.0, LV, 500, 10) == (2, 5000.0)                # (100 - 90) x 500
    assert risk.lots_for(rules(), 1_000_000, 100.0, LV, 500, 1)[0] == 1                        # the symbol's own lots are the most
    assert risk.lots_for(rules(), 100_000, 100.0, LV, 500, 2)[0] == 0
    assert risk.lots_for(rules(risk_pct=0), 100_000, 100.0, LV, 500, 2)[0] == 2
    assert "over your ₹1,000" in risk.option_broken(rules(), 100_000, 100.0, LV, 500)[0]


def test_the_day_counts_losses_in_a_row_from_the_latest_exit():
    row = lambda status, pnl, at: {"status": status, "pnl": pnl, "exit_time": at}
    got = risk.day_state([row("CLOSED", -100, "10:00"), row("CLOSED", 500, "09:30"), row("CLOSED", -50, "11:00"), row("OPEN", None, None), row("SKIPPED", None, None)])
    assert got == {"pnl": 350, "streak": 2, "taken": 4}


def test_the_fundamental_check_only_stops_a_stocks_ce():
    funds = {"GOOD": {"pass": True, "stale": False, "failed": []}, "BAD": {"pass": False, "stale": False, "failed": ["Debt/Equity < 1"]}}
    assert risk.fund_refusal("gate", 1, "GOOD", funds) is None
    assert "Debt/Equity" in risk.fund_refusal("gate", 1, "BAD", funds)
    assert "unknown" in risk.fund_refusal("gate", 1, "NEW", funds)
    assert risk.fund_refusal("gate", -1, "BAD", funds) is None and risk.fund_refusal("gate", 1, "NIFTY", {}) is None
    assert risk.fund_refusal("show", 1, "BAD", funds) is None


def test_the_fundamental_view_has_the_valuation_multiples():
    v = risk.view({"annual": {}, "quarterly": {}, "info": {"pe": 21.456, "pb": 3.1, "ev_ebitda": float("inf"), "sector": "Financial Services"}})
    assert (v["pe"], v["pb"], v["ev_ebitda"], v["stale"], v["pass"]) == (21.46, 3.1, None, True, False)


class Pool:
    def __init__(self):
        self.calls = []

    def acquire(self):
        pool = self

        class Conn:
            async def execute(self, sql, *args):
                pool.calls.append((sql, args))

        class Ctx:
            async def __aenter__(self):
                return Conn()

            async def __aexit__(self, *a):
                return False
        return Ctx()


def test_a_note_says_why_it_fired_what_can_go_wrong_and_how_it_ended():
    pool = Pool()
    cfg = cb.BacktestReq(symbols=["X"], start=dt.date(2026, 11, 5), end=dt.date(2026, 11, 5), strategy="vwap_early").settings()
    asyncio.run(research.record(pool, name="My setup", und="RELIANCE", cfg=cfg, t=T, events={"RELIANCE": "Dividend"}, flags=["too small"], alerted=True, watch_key="k1",
                                option={"contract": "RELIANCE26NOV1000CE", "premium": 100.0, "stop": 90.0, "target": 120.0, "lots": 2, "qty": 1000}))
    args = pool.calls[0][1]
    assert args[0] == f"My setup|RELIANCE|{T['entry_t']}|1" and args[1] == dt.date(2026, 11, 5) and args[9] == 2.0
    assert "early VWAP cross" in args[10] and "event today: Dividend" in args[11] and args[12] == "too small" and args[14:17] == (True, False, "k1")
    assert "2 lots (1,000 qty), risk ₹10,000" in args[17]
    asyncio.run(research.watched_result(pool, "k1", "STOP", 990.0, 5))
    assert pool.calls[1][1] == ("k1", "Stop hit", 990.0, 5) and "pnl IS NULL" in pool.calls[1][0]
    assert "Not SEBI registered" in research.DISCLOSURE


def test_the_csv_keeps_a_spreadsheet_from_running_a_cell():
    note = {k: None for k in research.COLUMNS}
    note.update(strategy="=cmd()", symbol="RELIANCE", entry=10.0)
    text = research.to_csv([note])
    assert text.splitlines()[0].startswith("day,time,symbol") and "'=cmd()" in text


def test_sharpe_uses_the_daily_results():
    t = lambda day, pnl: {"day": day, "pnl": pnl, "points": 0, "pct": 0, "why": "SL", "exit_t": 0}
    assert cb.summarise([t("a", 100)])["sharpe"] is None
    assert cb.summarise([t("a", 100), t("a", 100), t("b", 100)])["sharpe"] == round(150 / 70.7106781 * 252 ** 0.5, 2)
