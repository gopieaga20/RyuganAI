"""Paper option orders whose entry, stop-loss and target are prices of the underlying (stock or index), not of the option.
The option is still bought and sold at its own premium: only the trigger is the underlying's price."""
import re
from typing import Optional

import autotrader

COLUMNS = (
    "ALTER TABLE positions ADD COLUMN IF NOT EXISTS und_sl NUMERIC(12,2)",
    "ALTER TABLE positions ADD COLUMN IF NOT EXISTS und_tp NUMERIC(12,2)",
    "ALTER TABLE orders ADD COLUMN IF NOT EXISTS und_entry NUMERIC(12,2)",
    "ALTER TABLE orders ADD COLUMN IF NOT EXISTS und_sl NUMERIC(12,2)",
    "ALTER TABLE orders ADD COLUMN IF NOT EXISTS und_tp NUMERIC(12,2)",
)


def und_of(symbol: str) -> Optional[str]:
    """The underlying of an option contract ('RELIANCE27OCT261260PE' -> 'RELIANCE'); None for anything else."""
    return autotrader.underlying_from_contract(symbol)


def direction(symbol: str, pos_type: str) -> str:
    """Which way the UNDERLYING has to move for the trade to gain: 'LONG' up (bought CE, sold PE), 'SHORT' down (bought PE, sold CE)."""
    return "LONG" if symbol.upper().endswith("CE") == (pos_type == "LONG") else "SHORT"


def problem(symbol: str, pos_type: str, ref: float, sl: float, tp: float) -> Optional[str]:
    """Why these stock-price levels are wrong for a trade entered with the underlying at `ref`, else None."""
    up = direction(symbol, pos_type) == "LONG"
    kind = f"{pos_type} {symbol.upper()[-2:]}"
    if (sl >= ref) if up else (sl <= ref):
        return f"Invalid stock stop-loss for a {kind}: it must be {'below' if up else 'above'} the stock price ({ref:.2f}), but you gave {sl:.2f}."
    if (tp <= ref) if up else (tp >= ref):
        return f"Invalid stock target for a {kind}: it must be {'above' if up else 'below'} the stock price ({ref:.2f}), but you gave {tp:.2f}."
    return None


def breached(symbol: str, pos_type: str, spot: float, sl: float, tp: float) -> Optional[str]:
    """'SL Hit' / 'Target Hit' when the underlying has reached the level."""
    up = direction(symbol, pos_type) == "LONG"
    if (spot <= sl) if up else (spot >= sl):
        return "SL Hit"
    if (spot >= tp) if up else (spot <= tp):
        return "Target Hit"
    return None


def crossed(spot: float, level: float, cross: str) -> bool:
    """A waiting entry: has the underlying reached `level`, coming from the side it was on when the order was placed?"""
    return spot >= level if cross == "up" else spot <= level


def placeholders(pos_type: str, premium: float) -> tuple:
    """Premium stop and target set where they cannot fire (the columns are required)."""
    far = round(premium * 50, 2)
    return (0.05, far) if pos_type == "LONG" else (far, 0.05)
