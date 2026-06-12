"""Trading strategies — pure functions over market data.

A strategy takes the current bar history + account state and returns a Signal.
It does NOT place orders, track positions, or call the broker. The caller
(backtest engine or live runner) is responsible for executing signals and
monitoring open positions.

This keeps strategies trivially testable and reusable across backtest/live.
"""
from dataclasses import dataclass
from datetime import time
from zoneinfo import ZoneInfo

import pandas as pd

ET = ZoneInfo("America/New_York")
MARKET_OPEN = time(9, 30)
MARKET_CLOSE = time(16, 0)


@dataclass
class Signal:
    """A decision the strategy made on this bar."""
    action: str  # "buy", "sell", "hold", "exit"
    qty: int = 0
    stop_price: float | None = None
    target_price: float | None = None
    reason: str = ""


@dataclass
class ORBConfig:
    range_minutes: int = 15
    risk_pct: float = 0.005          # 0.5% of equity at risk per trade
    target_r_multiple: float = 2.0    # 2:1 reward:risk
    max_position_dollars: float = 10_000.0
    force_exit_et: time = time(15, 55)


@dataclass
class ORBState:
    """Per-day state the caller maintains for the strategy."""
    traded_today: bool = False
    in_position: bool = False
    entry_price: float = 0.0
    stop_price: float = 0.0
    target_price: float = 0.0
    qty: int = 0


def _to_et(ts: pd.Timestamp) -> pd.Timestamp:
    """Convert a UTC-aware timestamp to America/New_York."""
    if ts.tz is None:
        ts = ts.tz_localize("UTC")
    return ts.tz_convert(ET)


def _opening_range(day_bars: pd.DataFrame, range_minutes: int) -> tuple[float, float] | None:
    """High and low of the first `range_minutes` of the regular session."""
    et_index = day_bars.index.map(_to_et)
    in_open = [
        MARKET_OPEN <= t.time() < time(MARKET_OPEN.hour, MARKET_OPEN.minute + range_minutes)
        for t in et_index
    ]
    or_bars = day_bars.loc[in_open]
    if or_bars.empty:
        return None
    return float(or_bars["high"].max()), float(or_bars["low"].min())


def _position_size(
    equity: float,
    entry: float,
    stop: float,
    config: ORBConfig,
) -> int:
    """How many shares to buy, respecting both risk-per-trade and position cap."""
    risk_per_share = entry - stop
    if risk_per_share <= 0:
        return 0
    risk_dollars = equity * config.risk_pct
    qty_by_risk = int(risk_dollars / risk_per_share)
    qty_by_cap = int(config.max_position_dollars / entry)
    return max(0, min(qty_by_risk, qty_by_cap))


def opening_range_breakout(
    day_bars: pd.DataFrame,
    equity: float,
    state: ORBState,
    config: ORBConfig = ORBConfig(),
) -> Signal:
    """Evaluate ORB on bars up through "now" (last row of `day_bars`).

    `day_bars` must be a chronologically-ordered DataFrame of 1-min bars
    for a single trading day, indexed by timestamp. Caller passes all bars
    seen so far today — the strategy looks at the latest one.

    Returns:
        Signal.action == "buy"  → caller should open a long with given qty/stop/target
        Signal.action == "exit" → caller should close any open position
        Signal.action == "hold" → do nothing
    """
    if day_bars.empty:
        return Signal(action="hold", reason="no bars yet")

    last = day_bars.iloc[-1]
    last_time_et = _to_et(day_bars.index[-1]).time()

    # If we're in a position, check stop / target / forced exit
    if state.in_position:
        if last["low"] <= state.stop_price:
            return Signal(action="exit", reason=f"stop hit at {state.stop_price:.2f}")
        if last["high"] >= state.target_price:
            return Signal(action="exit", reason=f"target hit at {state.target_price:.2f}")
        if last_time_et >= config.force_exit_et:
            return Signal(action="exit", reason="EOD forced exit")
        return Signal(action="hold", reason="position open, no trigger")

    # No position. Are we eligible to enter?
    if state.traded_today:
        return Signal(action="hold", reason="already traded today")

    # Need the opening range complete before any breakout can be evaluated
    range_end = time(MARKET_OPEN.hour, MARKET_OPEN.minute + config.range_minutes)
    if last_time_et < range_end:
        return Signal(action="hold", reason="still building opening range")

    if last_time_et >= config.force_exit_et:
        return Signal(action="hold", reason="too late in day to open")

    or_levels = _opening_range(day_bars, config.range_minutes)
    if or_levels is None:
        return Signal(action="hold", reason="no opening-range bars")
    or_high, or_low = or_levels

    # Breakout trigger: last bar closed above OR high
    if last["close"] <= or_high:
        return Signal(action="hold", reason="no breakout")

    entry = float(last["close"])
    stop = or_low
    risk = entry - stop
    target = entry + risk * config.target_r_multiple

    qty = _position_size(equity, entry, stop, config)
    if qty == 0:
        return Signal(action="hold", reason="position size rounds to 0 shares")

    return Signal(
        action="buy",
        qty=qty,
        stop_price=stop,
        target_price=target,
        reason=f"breakout: close {entry:.2f} > OR high {or_high:.2f}, OR low {or_low:.2f}",
    )
