"""Historical and recent bar data from Alpaca.

Free Alpaca data uses the IEX feed (realtime but only IEX-routed trades).
That's fine for learning and signal development. The SIP feed (full market)
costs $99/mo and matters more when you go live.
"""
from datetime import datetime, timedelta, timezone

import pandas as pd
from alpaca.data.enums import DataFeed
from alpaca.data.historical import StockHistoricalDataClient
from alpaca.data.requests import StockBarsRequest
from alpaca.data.timeframe import TimeFrame, TimeFrameUnit

from config import ALPACA_API_KEY, ALPACA_SECRET_KEY, assert_credentials

_TIMEFRAMES = {
    "1Min": TimeFrame(1, TimeFrameUnit.Minute),
    "5Min": TimeFrame(5, TimeFrameUnit.Minute),
    "15Min": TimeFrame(15, TimeFrameUnit.Minute),
    "1Hour": TimeFrame(1, TimeFrameUnit.Hour),
    "1Day": TimeFrame(1, TimeFrameUnit.Day),
}


def _client() -> StockHistoricalDataClient:
    assert_credentials()
    return StockHistoricalDataClient(ALPACA_API_KEY, ALPACA_SECRET_KEY)


def get_bars_between(
    symbol: str,
    timeframe: str,
    start: datetime,
    end: datetime,
) -> pd.DataFrame:
    """Return OHLCV bars for `symbol` between `start` and `end` (UTC datetimes).

    Columns: open, high, low, close, volume, trade_count, vwap.
    Index: timestamp (UTC).
    """
    if timeframe not in _TIMEFRAMES:
        raise ValueError(f"timeframe must be one of {list(_TIMEFRAMES)}")

    request = StockBarsRequest(
        symbol_or_symbols=symbol,
        timeframe=_TIMEFRAMES[timeframe],
        start=start,
        end=end,
        feed=DataFeed.IEX,
    )
    bars = _client().get_stock_bars(request)
    df = bars.df
    if df.empty:
        return df
    # Multi-symbol requests return a MultiIndex (symbol, timestamp); drop the symbol level
    return df.reset_index(level=0, drop=True)


def get_bars(symbol: str, timeframe: str, lookback_minutes: int) -> pd.DataFrame:
    """Return OHLCV bars for `symbol` going back `lookback_minutes` from now."""
    end = datetime.now(timezone.utc)
    start = end - timedelta(minutes=lookback_minutes)
    return get_bars_between(symbol, timeframe, start, end)
