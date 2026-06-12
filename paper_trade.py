"""Live paper-trade runner for the ORB strategy.

How to use tomorrow:
    1. Activate venv: .\\.venv\\Scripts\\Activate.ps1
    2. Run: python paper_trade.py
    3. Leave it running. It waits for market open if you start early.
    4. Watch logs/learntrading.log for decisions.
    5. Ctrl-C any time to stop — it'll close any open position before exiting.

The same strategy function used in backtest.py is called here, so behavior
should match. Differences vs backtest:
  - 30-second polling instead of bar-by-bar walk
  - Real Alpaca paper fills (price may differ slightly from the close used
    by the strategy)
  - Network/API errors are caught and the loop continues
"""
import logging
import time as time_module
from datetime import datetime, time, timezone
from zoneinfo import ZoneInfo

from broker import AlpacaBroker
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
POLL_SECONDS = 30
SYMBOL = "SPY"

log = logging.getLogger(__name__)


def _now_et() -> datetime:
    return datetime.now(ET)


def _market_open_today_utc() -> datetime:
    now = _now_et()
    open_et = datetime.combine(now.date(), MARKET_OPEN, tzinfo=ET)
    return open_et.astimezone(timezone.utc)


def _wait_for_open(broker: AlpacaBroker) -> bool:
    """Block until the market is open. Returns False if it won't open today."""
    while True:
        if broker.is_market_open():
            return True
        now = _now_et()
        if now.time() >= MARKET_CLOSE:
            log.info("Past 4 PM ET — market is closed for the day. Exiting.")
            return False
        log.info("Market closed. Sleeping 60s. (Currently %s ET)", now.strftime("%H:%M:%S"))
        time_module.sleep(60)


def _reconcile_startup(broker: AlpacaBroker) -> None:
    """If we already hold SPY when starting (e.g. restart mid-day), flatten it."""
    pos = broker.get_position(SYMBOL)
    if pos is not None and pos.qty != 0:
        log.warning("Found existing %s position of %.0f shares on startup — closing for clean slate.",
                    SYMBOL, pos.qty)
        broker.close_position(SYMBOL)


def _fetch_today_bars(now_utc: datetime):
    return get_bars_between(SYMBOL, "1Min", _market_open_today_utc(), now_utc)


def run() -> None:
    setup_logging()
    log.info("=" * 60)
    log.info("ORB paper-trade runner starting")

    broker = AlpacaBroker()
    _reconcile_startup(broker)

    if not _wait_for_open(broker):
        return

    config = ORBConfig()
    state = ORBState()

    log.info("Market is open. Polling every %ds.", POLL_SECONDS)

    try:
        while True:
            now_et = _now_et()
            now_utc = datetime.now(timezone.utc)

            # Stop loop after the close
            if now_et.time() >= MARKET_CLOSE:
                log.info("Market closed. Final state: traded_today=%s, in_position=%s",
                         state.traded_today, state.in_position)
                if state.in_position:
                    log.warning("Position still open at close — flattening now.")
                    broker.close_position(SYMBOL)
                break

            try:
                bars = _fetch_today_bars(now_utc)
                if bars.empty:
                    log.debug("No bars yet.")
                    time_module.sleep(POLL_SECONDS)
                    continue

                # Convert to ET and restrict to regular session
                bars_et = bars.copy()
                bars_et.index = bars_et.index.tz_convert(ET)
                bars_et = bars_et.between_time(
                    MARKET_OPEN.strftime("%H:%M"),
                    MARKET_CLOSE.strftime("%H:%M"),
                )
                if bars_et.empty:
                    time_module.sleep(POLL_SECONDS)
                    continue

                account = broker.get_account()
                signal = opening_range_breakout(bars_et, account.equity, state, config)

                log.info("[%s ET] bars=%d last_close=%.2f equity=$%.0f → %s (%s)",
                         now_et.strftime("%H:%M:%S"),
                         len(bars_et),
                         float(bars_et.iloc[-1]["close"]),
                         account.equity,
                         signal.action,
                         signal.reason)

                if signal.action == "buy":
                    order_id = broker.buy(SYMBOL, signal.qty)
                    state.traded_today = True
                    state.in_position = True
                    state.entry_price = float(bars_et.iloc[-1]["close"])
                    state.stop_price = signal.stop_price
                    state.target_price = signal.target_price
                    state.qty = signal.qty
                    log.info("BUY %d %s @ ~%.2f  stop=%.2f  target=%.2f  order=%s",
                             signal.qty, SYMBOL, state.entry_price,
                             state.stop_price, state.target_price, order_id)

                elif signal.action == "exit" and state.in_position:
                    broker.close_position(SYMBOL)
                    log.info("EXIT %s: %s", SYMBOL, signal.reason)
                    state.in_position = False
                    # state.traded_today stays True → enforces one trade per day

            except Exception:
                log.exception("Error in poll loop — continuing.")

            time_module.sleep(POLL_SECONDS)

    except KeyboardInterrupt:
        log.info("Interrupted by user.")
        if state.in_position:
            log.warning("Closing open position before exit.")
            try:
                broker.close_position(SYMBOL)
            except Exception:
                log.exception("Failed to close position on shutdown — check Alpaca dashboard.")

    log.info("ORB paper-trade runner stopped.")


if __name__ == "__main__":
    run()
