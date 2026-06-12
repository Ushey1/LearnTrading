"""Loads API credentials and runtime settings from .env."""
import os
from pathlib import Path
from dotenv import load_dotenv

# Pin to project root so .env loads correctly regardless of CWD
# (matters when Task Scheduler launches the script).
load_dotenv(Path(__file__).parent / ".env")

ALPACA_API_KEY = os.getenv("ALPACA_API_KEY", "")
ALPACA_SECRET_KEY = os.getenv("ALPACA_SECRET_KEY", "")
ALPACA_PAPER = os.getenv("ALPACA_PAPER", "true").lower() == "true"


def assert_credentials() -> None:
    if not ALPACA_API_KEY or not ALPACA_SECRET_KEY:
        raise RuntimeError(
            "Missing Alpaca credentials. Copy .env.example to .env and fill in your keys."
        )
