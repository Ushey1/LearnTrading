"""Proof-of-life: connects to Alpaca paper account, prints account info
and the last 30 minutes of SPY 1-minute bars.

Run this first after setting up .env to confirm everything works.

Usage:
    python hello_market.py
"""
import logging

from broker import AlpacaBroker
from logging_setup import setup_logging
from market_data import get_bars

log = logging.getLogger(__name__)


def main() -> None:
    setup_logging()

    broker = AlpacaBroker()

    account = broker.get_account()
    log.info("=== Account ===")
    log.info(f"  Cash:          ${account.cash:>12,.2f}")
    log.info(f"  Equity:        ${account.equity:>12,.2f}")
    log.info(f"  Buying power:  ${account.buying_power:>12,.2f}")
    log.info("  Market open:   %s", broker.is_market_open())

    log.info("=== Last 30 minutes of SPY (1-min bars) ===")
    bars = get_bars("SPY", "1Min", lookback_minutes=30)
    if bars.empty:
        log.warning("  No bars returned. Market may be closed.")
        return

    log.info("\n%s", bars[["open", "high", "low", "close", "volume"]].tail(10))

    last_close = bars["close"].iloc[-1]
    first_open = bars["open"].iloc[0]
    pct = (last_close - first_open) / first_open * 100
    log.info(
        "30-min move: %+.3f%%  (open %.2f -> close %.2f)",
        pct, first_open, last_close,
    )


if __name__ == "__main__":
    main()
