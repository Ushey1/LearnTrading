# LearnTrading

A project to learn day-trading by building a SPY paper-trading bot — eventually targeting 0DTE options. Starts with SPY equity to get the data and order pipeline right, then layers options on once the fundamentals work.

## What's here

| File | Purpose |
| --- | --- |
| `config.py` | Loads API keys from `.env` |
| `broker.py` | All Alpaca-specific code. Swap this file to switch brokers later. |
| `market_data.py` | Fetches historical / intraday SPY bars |
| `logging_setup.py` | Configures logging to terminal + `logs/learntrading.log` |
| `strategies.py` | Strategy functions (currently: Opening Range Breakout, long-only) |
| `backtest.py` | Replays history through a strategy and reports P&L stats |
| `paper_trade.py` | Live runner — places real paper orders during market hours |
| `hello_market.py` | Smoke test: prints account info and recent SPY bars |

## Setup (Windows / PowerShell)

1. **Create an Alpaca paper account** at https://alpaca.markets → Paper Trading dashboard → generate API keys.

2. **Set up Python environment** from `d:\LearnTrading`:
    ```powershell
    py -m venv .venv
    .\.venv\Scripts\Activate.ps1
    pip install -r requirements.txt
    ```
    If PowerShell blocks the activate script, run once: `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`

3. **Add your keys**: `Copy-Item .env.example .env`, then open `.env` and paste the paper API key + secret.

4. **Smoke test**: `python hello_market.py` — should print $100k paper balance and (during market hours) recent SPY bars.

## Strategy: Opening Range Breakout (ORB), long-only

Rules:
- **Opening range** = high/low of SPY in the first 15 minutes (9:30–9:45 ET)
- **Entry**: after 9:45, when a 1-min close breaks above the OR high, buy at that close
- **Stop loss**: at the OR low (if SPY falls back into the range, breakout failed)
- **Target**: 2R (2× the risk distance above entry)
- **Forced exit**: 3:55 PM ET if neither stop nor target hit
- **Position cap**: $10,000 (a hard ceiling on how much capital can be deployed per trade)
- **Risk cap**: 0.5% of equity per trade
- **One trade per day**, no re-entries

## Running a backtest

```powershell
python backtest.py --days 60
python backtest.py --days 30 --save logs\orb_trades.csv
```

## Automating bot startup (Windows Task Scheduler)

To avoid having to manually launch the bot every morning — and to survive Windows updates and reboots — register the included task XML once:

```powershell
schtasks /create /tn "LearnTrading_ORB" /xml D:\LearnTrading\paper_trade_task.xml /f
```

That schedules `paper_trade.py` to launch every weekday at **9:25 AM ET** with the venv's Python. The bot itself exits cleanly at 4 PM, so there's nothing to schedule for shutdown.

Verify and manage:
```powershell
schtasks /query /tn "LearnTrading_ORB" /v          # check status
schtasks /run /tn "LearnTrading_ORB"               # trigger manually (test)
schtasks /change /tn "LearnTrading_ORB" /disable   # pause the schedule
schtasks /change /tn "LearnTrading_ORB" /enable    # resume
schtasks /delete /tn "LearnTrading_ORB" /f         # remove entirely
```

Caveats:
- **The PC must be on at 9:25 AM ET.** The task wakes the machine from sleep, but can't power on a shutdown PC.
- **`StartWhenAvailable=false`** in the XML — if your PC was off at 9:25, the task won't "catch up" later. You'd manually run the bot, or skip the day. (This is intentional — entering ORB at 11 AM with a stale signal is worse than not trading.)
- Logs still go to `logs/learntrading.log` as usual.

## Manual startup (if Task Scheduler isn't set up)

- [ ] Activate venv: `.\.venv\Scripts\Activate.ps1`
- [ ] Sanity check connection: `python hello_market.py`
- [ ] Confirm paper account has no leftover positions on the Alpaca dashboard
- [ ] Start the bot any time before 9:30 ET: `python paper_trade.py`
    - If started before open, it waits for 9:30 automatically
    - It will close any existing SPY position on startup (clean slate)

## During market hours (9:30–4:00 PM ET)

- Watch `logs/learntrading.log` for decisions. The bot logs every poll (every 30s):
    - `still building opening range` (9:30–9:45)
    - `no breakout` (after 9:45 if SPY hasn't broken the OR high yet)
    - `BUY ... stop=X target=Y` (when it enters)
    - `EXIT: stop hit / target hit / EOD forced exit`
- Most days you'll see exactly **one trade**. Some days zero (no breakout).
- Ctrl-C any time to stop — the bot will close any open position before exiting.

## Post-market review

- Check the final state in the log
- Compare to backtest expectations: ~50% win rate, average outcome ~$5/trade
- The Alpaca dashboard's "Activity" tab shows the actual fills (may differ slightly from the bar close prices the bot uses for decisions — that's slippage, normal)

## A note on the data feed

The free Alpaca feed is **IEX-only** — real-time but only IEX-routed trades. Fine for learning and signal development. Full **SIP** feed is $99/mo and matters more when you go live with real money.

## A note on 0DTE

0DTE = options expiring the same day. Cheap, decay to zero in hours, move violently on small SPX moves. Retail loss rate is brutal. Building a bot to test 0DTE strategies is great practice; expecting it to print money is unrealistic. Treat profitability as a hypothesis to disprove, not a goal.

## Next phases

- Run ORB live for ~2 weeks on paper, log every trade, compute live win rate
- Compare live results to backtest — if they diverge significantly, the backtest has a bug or the strategy isn't robust
- Add short-side breakouts (mirror logic) once long-side is understood
- **Then** layer in SPY 0DTE call/put buying on the same breakout signal — same rules, options instrument
- Eventually: vertical spreads (limited-risk options structures) to reduce premium decay exposure
