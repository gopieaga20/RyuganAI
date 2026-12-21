"""Which strategies did better: outcome words, R, win rate, ranking."""
import research


def note(strategy, result, entry=100.0, stop=90.0, target=120.0, symbol="NIFTY", traded=False, pnl=None):
    return {"strategy": strategy, "symbol": symbol, "entry": entry, "stop": stop, "target": target, "result": result, "traded": traded, "pnl": pnl}


def test_outcome_words_of_the_follow_up_and_of_paper_trades():
    assert research.outcome("Target hit") == research.outcome("Target") == "target"
    assert research.outcome("Stop hit") == research.outcome("SL Hit") == research.outcome("SL (close)") == "stop"
    assert research.outcome("Square-off 15:15") == research.outcome("Manual Square Off") == research.outcome("VWAP flip") == "other"
    assert research.outcome(None) == research.outcome("") == "pending"


def test_r_win_rate_and_ranking():
    rows = research.performance([
        note("A", "Target hit"), note("A", "Target hit"), note("A", "Stop hit"),                      # +2 +2 -1 = +3 R over 3
        note("B", "Stop hit"), note("B", "Stop hit"), note("B", None), note("B", "Square-off 15:15"),
        note("C", "Target hit", target=None),                                                         # no target: counted, no R
    ])
    a, b, c = (next(r for r in rows if r["strategy"] == s) for s in "ABC")
    assert (a["signals"], a["target"], a["stop"], a["net_r"], a["avg_r"], a["win_rate"]) == (3, 2, 1, 3.0, 1.0, 66.7)
    assert (b["signals"], b["stop"], b["other"], b["pending"], b["net_r"], b["win_rate"]) == (4, 2, 1, 1, -2.0, 0.0)
    assert c["signals"] == 1 and c["avg_r"] is None
    assert [r["strategy"] for r in rows] == ["A", "B", "C"]                                           # best average R first, unknown last
    assert a["few"] is True


def test_a_symbol_filter_and_paper_money():
    rows = research.performance([note("A", "Target", symbol="SENSEX", traded=True, pnl=1500), note("A", "SL Hit", symbol="NIFTY", traded=True, pnl=-400)], "SENSEX")
    assert len(rows) == 1 and rows[0]["signals"] == 1 and rows[0]["paper_trades"] == 1 and rows[0]["paper_pnl"] == 1500
