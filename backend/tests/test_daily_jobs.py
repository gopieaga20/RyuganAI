"""Once-a-day jobs (daily_jobs.py): a restart or a failure at the exact minute no longer loses the day's message."""
import asyncio
import datetime as dt
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest

import auth
import daily_jobs

IST = dt.timezone(dt.timedelta(hours=5, minutes=30))


def at(h, m, day=9):
    return dt.datetime(2026, 12, day, h, m, tzinfo=IST)


@pytest.fixture
def store(monkeypatch):
    kept = {}

    async def get(_pool, key, default=""):
        return kept.get(key, default)

    async def put(_pool, key, value):
        kept[key] = value
    monkeypatch.setattr(auth, "get_setting", get)
    monkeypatch.setattr(auth, "set_setting", put)
    return kept


def runs(*results):
    left, calls = list(results), []

    async def job(today):
        calls.append(today)
        r = left.pop(0)
        if isinstance(r, Exception):
            raise r
        return r
    return job, calls


def go(job, when):
    return asyncio.run(daily_jobs.tick(None, "premarket", when, job))


def test_a_late_start_still_sends_once(store):
    job, calls = runs(daily_jobs.SENT)
    assert go(job, at(8, 30)) is None                                 # not due yet
    assert go(job, at(9, 20)) == daily_jobs.SENT                      # the app was restarting at 08:45
    assert go(job, at(9, 21)) is None and len(calls) == 1
    assert asyncio.run(daily_jobs.report(None))[0]["result"] == daily_jobs.SENT


def test_nothing_after_the_latest_time_or_at_the_weekend(store):
    job, calls = runs()
    assert go(job, at(11, 1)) is None and go(job, at(9, 0, day=12)) is None and calls == []


def test_a_failure_is_tried_again_later(store):
    job, calls = runs(RuntimeError("no network"), daily_jobs.SENT)
    assert go(job, at(8, 45)).startswith("failed: RuntimeError")
    assert go(job, at(8, 47)) is None                                 # too soon
    assert go(job, at(8, 51)) == daily_jobs.SENT and len(calls) == 2


def test_switched_off_is_looked_at_again(store):
    job, _ = runs(daily_jobs.OFF, daily_jobs.SENT)
    assert go(job, at(8, 45)) == daily_jobs.OFF
    assert go(job, at(8, 46)) == daily_jobs.SENT
