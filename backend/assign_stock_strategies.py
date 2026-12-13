"""Give every approved strategy to every stock of the scan list. Run from the project folder, then restart the app.

    python backend/assign_stock_strategies.py                    only shows what would change
    python backend/assign_stock_strategies.py --apply            does it: Telegram signals on, Paper left as it is
    python backend/assign_stock_strategies.py --paper --apply    the same, and auto paper-trades those stocks

With --indices it is the Nifty, the Bank Nifty and the Sensex instead, and they get every running strategy, approved or not:

    python backend/assign_stock_strategies.py --indices --paper --apply

Without it the indices keep what they have. Lots and max trades a day of each stock are kept. Virtual money and messages only:
nothing here places a broker order. The reverse: remove_stock_strategies.py.
"""
import argparse
import asyncio
import json
import os

import main  # noqa: F401  (loads backend/.env and the app's hooks)
import asyncpg

import auth
import autotrader
import strategy_live as sl


INDICES = (sl.NIFTY_SYMBOL, "BANK NIFTY", "SENSEX")


def plan(running: list, saved: dict, universe: list, paper: bool = False, indices: bool = False):
    """(the per-symbol choices to store, [(symbol, how many strategies it gets, Paper on)] for the symbols that change)."""
    wanted = [e for e in running if indices or e["approved"]]
    out, changed, seen = dict(saved), [], set()
    for symbol in INDICES if indices else [*universe, *saved]:
        und = sl.und_of(symbol)
        if und in seen or (not indices and und in sl.INDEX_NAMES):
            continue
        seen.add(und)
        names = [e["name"] for e in wanted if sl.pickable(e, und)]
        if not names:
            continue
        now = sl.symbol_cfg(symbol, running, saved)
        new = {**{k: now[k] for k in ("lots", "max_trades", "fund_check")}, "strategies": names, "paper": paper or now["paper"], "alert": True}
        out[und] = new
        if (now["strategies"], now["paper"], now["alert"]) != (names, new["paper"], True):
            changed.append((und, len(names), new["paper"]))
    return out, changed


def missing(universe: list) -> list:
    """The indices the scan list lacks (the app trades and alerts only what is on it; the Nifty is always there)."""
    have = {sl.und_of(x) for x in universe} | {sl.UNDERLYING}
    return [x for x in INDICES if sl.und_of(x) not in have]


async def run(apply: bool, paper: bool, indices: bool) -> None:
    pool = await asyncpg.create_pool(os.environ["DATABASE_URL"], min_size=1, max_size=2)
    try:
        now = await sl.load(pool)
        names = [e["name"] for e in now["strategies"] if indices or e["approved"]]
        if not names:
            print("No strategy to give. Approve one on the Backtest page (or run setup_doc_strategies.py --alerts) first.")
            return
        print(f"{'Running' if indices else 'Approved'} strategies ({len(names)}): {', '.join(names)}")
        universe = list((await autotrader.load_settings(pool)).get("universe") or [])
        saved, changed = plan(now["strategies"], now["symbols"], universe, paper, indices)
        add = missing(universe) if indices else []
        if add:
            print(f"Added to the scan list: {', '.join(add)}")
        for und, n, on in changed:
            print(f"{und}: {n} strategies, paper {'on' if on else 'off'}")
        if not changed and not add:
            print("Every symbol already has them. Nothing to do.")
        elif not apply:
            print(f"{len(changed)} symbols would change. Run again with --apply to do it.")
        else:
            await auth.set_setting(pool, sl.SYMBOLS_KEY, json.dumps(saved))
            change = {**({"universe": universe + add} if add else {}), **({"enabled": True} if paper else {})}
            if change:
                await autotrader.save_settings(pool, change)
            print(f"Done: {len(changed)} symbols changed. Positions open at once, over all symbols: {now['max_open']}.")
    finally:
        await pool.close()


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--apply", action="store_true", help="make the change (without it, only list)")
    ap.add_argument("--paper", action="store_true", help="also auto paper-trade them")
    ap.add_argument("--indices", action="store_true", help="the Nifty, Bank Nifty and Sensex get every running strategy (instead of the stocks)")
    args = ap.parse_args()
    asyncio.run(run(args.apply, args.paper, args.indices))
