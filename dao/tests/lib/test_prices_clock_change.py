"""DaPrices.get_prices on the day of a clock change."""

import datetime
import logging
from types import SimpleNamespace

import pandas as pd
import pytest

from dao.lib import da_prices


class _Db:
    def __init__(self):
        self.saved = []

    def get_time_border_record(self, code):
        return None

    def savedata(self, df):
        self.saved.append(df)


def _fixed_now(value: datetime.datetime):
    class _Now(datetime.datetime):
        @classmethod
        def now(cls, tz=None):
            return value

    return _Now


@pytest.mark.parametrize(
    ("now", "end"),
    [
        (datetime.datetime(2026, 10, 25, 13, 0, 0), "2026-10-27 00:00:00+01:00"),
        (datetime.datetime(2026, 10, 25, 9, 0, 0), "2026-10-26 00:00:00+01:00"),
        (datetime.datetime(2026, 3, 29, 13, 0, 0), "2026-03-31 00:00:00+02:00"),
        (datetime.datetime(2026, 3, 28, 13, 0, 0), "2026-03-30 00:00:00+02:00"),
    ],
)
def test_default_end_is_local_midnight(monkeypatch, caplog, now, end):
    monkeypatch.setattr(da_prices.datetime, "datetime", _fixed_now(now))
    prices = da_prices.DaPrices(SimpleNamespace(interval="1hour"), _Db())
    with caplog.at_level(logging.DEBUG):
        prices.get_prices("none")
    line = next(r.getMessage() for r in caplog.records if "tarieven ophalen" in r.getMessage())
    assert line.endswith(f"tot {end}")


def test_nordpool_fetches_each_local_day_once(monkeypatch):
    monkeypatch.setattr(
        da_prices.datetime,
        "datetime",
        _fixed_now(datetime.datetime(2026, 10, 26, 13, 0, 0)),
    )
    prices = da_prices.DaPrices(SimpleNamespace(interval="1hour"), _Db())
    fetched = []

    def fake_fetch(resolution, date):
        fetched.append((date.date(), date.utcoffset().total_seconds() / 3600))
        return pd.DataFrame(
            [[str(int(date.timestamp())), "da", 0.1]], columns=["time", "code", "value"]
        )

    monkeypatch.setattr(prices, "_get_prices_nordpool", fake_fetch)
    prices.get_prices("nordpool", datetime.datetime(2026, 10, 24), None)
    assert fetched == [
        (datetime.date(2026, 10, 24), 2),
        (datetime.date(2026, 10, 25), 2),
        (datetime.date(2026, 10, 26), 1),
        (datetime.date(2026, 10, 27), 1),
    ]


def test_nordpool_stops_at_the_first_missing_day(monkeypatch):
    monkeypatch.setattr(
        da_prices.datetime,
        "datetime",
        _fixed_now(datetime.datetime(2026, 11, 28, 13, 0, 0)),
    )
    db = _Db()
    prices = da_prices.DaPrices(SimpleNamespace(interval="1hour"), db)
    fetched = []

    def fake_fetch(resolution, date):
        fetched.append(date.date())
        if date.day == 26:
            raise RuntimeError("Nordpool down")
        return pd.DataFrame(
            [[str(int(date.timestamp())), "da", 0.1]], columns=["time", "code", "value"]
        )

    monkeypatch.setattr(prices, "_get_prices_nordpool", fake_fetch)
    prices.get_prices("nordpool", datetime.datetime(2026, 11, 25), None)
    # no later day is saved after a gap, so the next run fetches 26-11 again
    assert fetched == [datetime.date(2026, 11, 25), datetime.date(2026, 11, 26)]
    assert len(db.saved) == 1 and len(db.saved[0]) == 1
