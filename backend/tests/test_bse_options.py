import angel_broker as ab

ROW = {"name": "SENSEX", "symbol": "SENSEX26D1077000CE", "token": "111", "expiry": "10DEC2026", "strike": "7700000.000000", "instrumenttype": "OPTIDX"}


def test_a_bse_option_gets_the_nse_style_name_and_keeps_its_own_symbol():
    symbol, c = ab._bse_option(ROW)
    assert symbol == "SENSEX10DEC2677000CE"
    assert (c["strike"], c["type"], c["exch"], c["bse_symbol"], c["token"]) == (77000.0, "CE", "BFO", "SENSEX26D1077000CE", "111")


def test_other_bse_rows_are_left_out():
    assert ab._bse_option({**ROW, "instrumenttype": "FUTIDX"}) is None
    assert ab._bse_option({**ROW, "name": "SENSEX50"}) is None
    assert ab._bse_option({**ROW, "strike": "-1"}) is None
