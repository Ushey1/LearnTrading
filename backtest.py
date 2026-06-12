"""Backtest the ORB strategy on historical SPY bars.

Walks bar-by-bar through each trading day, applies the same strategy
function used in live trading, and reports per-trade P&L plus aggregate
stats.

Fill assumptions (standard backtest simplifications):
- Stop hit: filled at stop_price exactly (no slippage)
- Target hit: filled at target_price exactly
- EOD forced exit: filled at the close of the trigger bar

Usage:
    python backtest.py
    python backtest.py --days 30
"""
import argparse
import logging
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pandas as pd

from logging_setup import setup_logging
from market_data import get_bars_between
from strategies import (
    MARKET_CLOSE,
    MARKET_OPEN,
    ORBConfig,
    ORBState,
    opening_range_breakout,
)

ET = ZoneInfo("America/New_York")
STARTING_EQUITY = 100_000.0  # fixed per-day equity for backtest sizing

log = logging.getLogger(__name__)


def _exit_fill_price(bar: pd.Series, state: ORBState, reason: str) -> float:
    if "stop" in reason:
        return state.stop_price
    if "target" in reason:
        return state.target_price
    return float(bar["close"])


def simulate_day(day_bars: pd.DataFrame, config: ORBConfig) -> dict | None:
    """Run the strategy through one trading day's bars. Returns a trade dict or None."""
    state = ORBState()
    entry_time = None
    entry_price = 0.0

    for i in range(len(day_bars)):
        bars_so_far = day_bars.iloc[: i + 1]
        signal = opening_range_breakout(bars_so_far, STARTING_EQUITY, state, config)

        if signal.action == "buy":
            state.traded_today = True
            state.in_position = True
            state.entry_price = float(day_bars.iloc[i]["close"])
            state.stop_price = signal.stop_price
            state.target_price = signal.target_price
            state.qty = signal.qty
            entry_time = day_bars.index[i]
            entry_price = state.entry_price

        elif signal.action == "exit":
            exit_price = _exit_fill_price(day_bars.iloc[i], state, signal.reason)
            pnl = (exit_price - entry_price) * state.qty
            return {
                "entry_time": entry_time,
                "entry_price": entry_price,
                "exit_time": day_bars.index[i],
                "exit_price": exit_price,
                "qty": state.qty,
                "pnl": pnl,
                "exit_reason": signal.reason,
            }

    # Still in position at the end of day_bars — exit at last close
    if state.in_position:
        last = day_bars.iloc[-1]
        exit_price = float(last["close"])
        pnl = (exit_price - entry_price) * state.qty
        return {
            "entry_time": entry_time,
            "entry_price": entry_price,
            "exit_time": day_bars.index[-1],
            "exit_price": exit_price,
            "qty": state.qty,
            "pnl": pnl,
            "exit_reason": "end of data",
        }

    return None


def run_backtest(days_back: int, config: ORBConfig) -> pd.DataFrame:
    end = datetime.now(timezone.utc)
    # Pad start so we definitely capture `days_back` trading days
    start = end - timedelta(days=days_back * 2)

    log.info("Fetching SPY 1-min bars from %s to %s …", start.date(), end.date())
    bars = get_bars_between("SPY", "1Min", start, end)
    if bars.empty:
        log.error("No bars returned. Check Alpaca subscription / market hours.")
        return pd.DataFrame()

    log.info("Got %d bars total. Filtering to regular session and grouping by day.", len(bars))

    # Convert index to ET for session filtering and day grouping
    bars_et = bars.copy()
    bars_et.index = bars_et.index.tz_convert(ET)
    bars_et = bars_et.between_time(
        MARKET_OPEN.strftime("%H:%M"),
        MARKET_CLOSE.strftime("%H:%M"),
    )

    trades = []
    for day, day_bars in bars_et.groupby(bars_et.index.date):
        if len(day_bars) < 30:
            continue  # skip half-days or sparse-data days
        trade = simulate_day(day_bars, config)
        if trade is not None:
            trades.append({"day": day, **trade})

    return pd.DataFrame(trades)


def report(trades: pd.DataFrame) -> None:
    if trades.empty:
        log.info("No trades to report.")
        return

    n = len(trades)
    wins = trades[trades["pnl"] > 0]
    losses = trades[trades["pnl"] <= 0]
    win_rate = len(wins) / n
    total_pnl = trades["pnl"].sum()
    avg_win = wins["pnl"].mean() if len(wins) else 0.0
    avg_loss = losses["pnl"].mean() if len(losses) else 0.0
    profit_factor = (wins["pnl"].sum() / -losses["pnl"].sum()) if len(losses) and losses["pnl"].sum() < 0 else float("inf")

    equity_curve = STARTING_EQUITY + trades["pnl"].cumsum()
    peak = equity_curve.cummax()
    drawdown = equity_curve - peak
    max_dd = drawdown.min()

    log.info("=" * 60)
    log.info("ORB Backtest Results")
    log.info("=" * 60)
    log.info("  Days tested:        %d", trades["day"].nunique())
    log.info("  Trades taken:       %d", n)
    log.info("  Win rate:           %.1f%%  (%d W / %d L)", win_rate * 100, len(wins), len(losses))
    log.info("  Total P&L:          $%+.2f", total_pnl)
    log.info("  Avg win:            $%+.2f", avg_win)
    log.info("  Avg loss:           $%+.2f", avg_loss)
    log.info("  Profit factor:      %.2f", profit_factor)
    log.info("  Max drawdown:       $%+.2f", max_dd)
    log.info("  Return on $%.0fk:   %+.2f%%", STARTING_EQUITY / 1000, total_pnl / STARTING_EQUITY * 100)

    log.info("\nExit reason breakdown:")
    for reason, count in trades["exit_reason"].apply(lambda r: r.split(" ")[0]).value_counts().items():
        log.info("  %-10s %d", reason, count)

    log.info("\nLast 10 trades:")
    cols = ["day", "entry_price", "exit_price", "qty", "pnl", "exit_reason"]
    log.info("\n%s", trades[cols].tail(10).to_string(index=False))


def main() -> None:
    setup_logging()

    parser = argparse.ArgumentParser()
    parser.add_argument("--days", type=int, default=60, help="Trading days of history to test")
    parser.add_argument("--save", type=str, default=None, help="Optional CSV path to save trades")
    args = parser.parse_args()

    config = ORBConfig()
    trades = run_backtest(args.days, config)
    report(trades)

    if args.save and not trades.empty:
        trades.to_csv(args.save, index=False)
        log.info("Saved %d trades to %s", len(trades), args.save)


if __name__ == "__main__":
    main()
