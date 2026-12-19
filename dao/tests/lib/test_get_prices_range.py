"""Date range that DaPrices.get_prices fetches when no end date is given."""

import datetime
import logging
from types import SimpleNamespace

import pytest

from dao.lib import da_prices


class _Db:
    def get_time_border_record(self, code):
        return None


def _fixed_now(value: datetime.datetime):
    class _Now(datetime.datetime):
        @classmethod
        def now(cls, tz=None):
            return value

    return _Now


@pytest.mark.parametrize(
    ("now", "start", "end"),
    [
        # a task scheduled at 12:00 that the scheduler starts 10 s early
        (datetime.datetime(2026, 11, 3, 11, 59, 50), "2026-11-03", "2026-11-05"),
        (datetime.datetime(2026, 11, 3, 11, 58, 0), "2026-11-03", "2026-11-04"),
        (datetime.datetime(2026, 11, 3, 12, 0, 5), "2026-11-03", "2026-11-05"),
        # the 00:00 run starts on the previous day
        (datetime.datetime(2026, 11, 3, 23, 59, 50), "2026-11-04", "2026-11-05"),
    ],
)
def test_end_follows_the_scheduled_hour(monkeypatch, caplog, now, start, end):
    monkeypatch.setattr(da_prices.datetime, "datetime", _fixed_now(now))
    prices = da_prices.DaPrices(SimpleNamespace(config_version=3, optimize=SimpleNamespace(interval="1hour")), _Db())
    with caplog.at_level(logging.DEBUG):
        prices.get_prices("none")
    line = next(r.getMessage() for r in caplog.records if "tarieven ophalen" in r.getMessage())
    assert f"voor {start} 00:00:00" in line
    assert f"tot {end} 00:00:00" in line


@pytest.mark.parametrize(
    ("now", "start_arg", "end"),
    [
        # the GUI passes today's date: tomorrow's prices are fetched too
        (datetime.datetime(2026, 11, 28, 18, 17, 35), "2026-11-28", "2026-11-30"),
        (datetime.datetime(2026, 11, 28, 9, 0, 0), "2026-11-28", "2026-11-29"),
        # a day in the past: every day from it on
        (datetime.datetime(2026, 11, 28, 18, 17, 35), "2026-11-20", "2026-11-30"),
        # tomorrow before 12:00: the start day is still fetched
        (datetime.datetime(2026, 11, 28, 9, 0, 0), "2026-11-29", "2026-11-30"),
        # the end is local midnight after a clock change
        (datetime.datetime(2026, 10, 25, 13, 0, 0), "2026-10-24", "2026-10-27"),
        (datetime.datetime(2026, 3, 29, 13, 0, 0), "2026-03-28", "2026-03-31"),
    ],
)
def test_start_date_only_fetches_up_to_the_default_end(
    monkeypatch, caplog, now, start_arg, end
):
    monkeypatch.setattr(da_prices.datetime, "datetime", _fixed_now(now))
    prices = da_prices.DaPrices(SimpleNamespace(config_version=3, optimize=SimpleNamespace(interval="1hour")), _Db())
    start_dt = datetime.datetime.strptime(start_arg, "%Y-%m-%d")
    with caplog.at_level(logging.DEBUG):
        prices.get_prices("none", start_dt)
    line = next(r.getMessage() for r in caplog.records if "tarieven ophalen" in r.getMessage())
    assert f"voor {start_arg} 00:00:00" in line
    assert f"tot {end} 00:00:00" in line


class _SavingDb(_Db):
    def __init__(self):
        self.saved = []

    def savedata(self, df):
        self.saved.append(df)


def test_nordpool_fetches_each_local_day_and_saves_it(monkeypatch):
    monkeypatch.setattr(
        da_prices.datetime,
        "datetime",
        _fixed_now(datetime.datetime(2026, 10, 26, 13, 0, 0)),
    )
    db = _SavingDb()
    prices = da_prices.DaPrices(SimpleNamespace(config_version=3, optimize=SimpleNamespace(interval="1hour")), db)
    fetched = []

    def fake_fetch(resolution, date):
        fetched.append((date.date(), date.utcoffset()))
        if date.day == 27:
            raise RuntimeError("Nordpool down")
        return da_prices.pd.DataFrame(
            [[str(int(date.timestamp())), "da", 0.1]], columns=["time", "code", "value"]
        )

    monkeypatch.setattr(prices, "_get_prices_nordpool", fake_fetch)
    prices.get_prices("nordpool", datetime.datetime(2026, 10, 24))
    days = [d for d, _ in fetched]
    assert days == [datetime.date(2026, 10, d) for d in (24, 25, 26, 27)]
    # each fetch starts at local midnight, before and after the clock change
    assert [o.total_seconds() / 3600 for _, o in fetched] == [2, 2, 1, 1]
    # every day is saved on its own, up to the first missing day
    assert len(db.saved) == 3


def test_nordpool_stops_at_the_first_missing_day(monkeypatch):
    monkeypatch.setattr(
        da_prices.datetime,
        "datetime",
        _fixed_now(datetime.datetime(2026, 11, 28, 13, 0, 0)),
    )
    db = _SavingDb()
    prices = da_prices.DaPrices(SimpleNamespace(config_version=3, optimize=SimpleNamespace(interval="1hour")), db)
    fetched = []

    def fake_fetch(resolution, date):
        fetched.append(date.date())
        if date.day == 26:
            raise RuntimeError("Nordpool down")
        return da_prices.pd.DataFrame(
            [[str(int(date.timestamp())), "da", 0.1]], columns=["time", "code", "value"]
        )

    monkeypatch.setattr(prices, "_get_prices_nordpool", fake_fetch)
    prices.get_prices("nordpool", datetime.datetime(2026, 11, 25))
    # no later day is saved after a gap, so the next run fetches 26-11 again
    assert fetched == [datetime.date(2026, 11, 25), datetime.date(2026, 11, 26)]
    assert len(db.saved) == 1
