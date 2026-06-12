"""Broker layer — all Alpaca-specific code lives here.

When you switch brokers later, replace this file. The rest of the project
calls these methods and never touches the Alpaca SDK directly.
"""
from dataclasses import dataclass

from alpaca.trading.client import TradingClient
from alpaca.trading.enums import OrderSide, TimeInForce
from alpaca.trading.requests import MarketOrderRequest

from config import ALPACA_API_KEY, ALPACA_PAPER, ALPACA_SECRET_KEY, assert_credentials


@dataclass
class Account:
    cash: float
    equity: float
    buying_power: float


@dataclass
class Position:
    symbol: str
    qty: float
    avg_entry_price: float
    market_value: float
    unrealized_pl: float


class AlpacaBroker:
    def __init__(self) -> None:
        assert_credentials()
        self._client = TradingClient(
            api_key=ALPACA_API_KEY,
            secret_key=ALPACA_SECRET_KEY,
            paper=ALPACA_PAPER,
        )

    def get_account(self) -> Account:
        a = self._client.get_account()
        return Account(
            cash=float(a.cash),
            equity=float(a.equity),
            buying_power=float(a.buying_power),
        )

    def is_market_open(self) -> bool:
        return self._client.get_clock().is_open

    def get_position(self, symbol: str) -> Position | None:
        try:
            p = self._client.get_open_position(symbol)
        except Exception:
            return None
        return Position(
            symbol=p.symbol,
            qty=float(p.qty),
            avg_entry_price=float(p.avg_entry_price),
            market_value=float(p.market_value),
            unrealized_pl=float(p.unrealized_pl),
        )

    def buy(self, symbol: str, qty: float) -> str:
        return self._submit(symbol, qty, OrderSide.BUY)

    def sell(self, symbol: str, qty: float) -> str:
        return self._submit(symbol, qty, OrderSide.SELL)

    def close_position(self, symbol: str) -> None:
        self._client.close_position(symbol)

    def _submit(self, symbol: str, qty: float, side: OrderSide) -> str:
        order = MarketOrderRequest(
            symbol=symbol,
            qty=qty,
            side=side,
            time_in_force=TimeInForce.DAY,
        )
        result = self._client.submit_order(order)
        return str(result.id)
