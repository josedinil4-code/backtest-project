"""
Main backtest runner.

Usage:
    python run_backtest.py --symbol RELIANCE --start 2024-09-01 --end 2025-02-28 --strategy orb
    python run_backtest.py --symbol INFY --start 2024-12-01 --end 2025-02-28 --strategy rsi --days 60
"""
from __future__ import annotations

import argparse
import datetime as dt
import logging

import broker
from data_fetcher import fetch_candles
from backtest_engine import BacktestEngine
from strategies import ORBStrategy, RSIMeanReversionStrategy, VolumeBreakoutStrategy
from analysis import BacktestAnalyzer

# Setup logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)-7s %(name)-10s %(message)s"
)
log = logging.getLogger("main")


def main():
    ap = argparse.ArgumentParser(description="Backtest trading strategies")
    ap.add_argument("--symbol", default="RELIANCE", help="Trading symbol")
    ap.add_argument("--start", help="Start date (YYYY-MM-DD), or use --days")
    ap.add_argument("--end", help="End date (YYYY-MM-DD), default=today")
    ap.add_argument("--days", type=int, help="Last N days (alternative to --start)")
    ap.add_argument("--strategy", default="orb", 
                    choices=["orb", "rsi", "volume"],
                    help="Strategy to backtest")
    ap.add_argument("--quantity", type=int, default=1, help="Share quantity per trade")
    ap.add_argument("--brokerage-pct", type=float, default=0.01, help="Brokerage % per side")
    ap.add_argument("--slippage-pct", type=float, default=0.05, help="Slippage %")
    ap.add_argument("--save", help="Save trades CSV to this file")
    args = ap.parse_args()
    
    # Parse dates
    if args.end:
        end = dt.datetime.strptime(args.end, "%Y-%m-%d")
    else:
        end = dt.datetime.now()
    
    if args.days:
        start = end - dt.timedelta(days=args.days)
    elif args.start:
        start = dt.datetime.strptime(args.start, "%Y-%m-%d")
    else:
        start = end - dt.timedelta(days=60)
    
    log.info("Backtesting %s from %s to %s using %s", 
             args.symbol, start.date(), end.date(), args.strategy)
    
    # Connect to Groww
    g = broker.connect()
    
    # Fetch data
    log.info("Fetching 5-min candles...")
    df = fetch_candles(g, args.symbol, start, end, interval="5minute", use_cache=True)
    
    if len(df) == 0:
        log.error("No data fetched")
        return
    
    log.info("Loaded %d candles from %s to %s", 
             len(df), df["ts"].min(), df["ts"].max())
    
    # Config for strategy
    cfg = {
        "quantity": args.quantity,
        "brokerage_pct": args.brokerage_pct,
        "slippage_pct": args.slippage_pct,
        "min_range_pct": 0.25,
        "max_range_pct": 2.0,
        "buffer_pct": 0.05,
        "rr_target": 1.5,
        "exit_cutoff_time": "15:30",
    }
    
    # Choose strategy
    if args.strategy == "orb":
        strategy = ORBStrategy(args.symbol, cfg)
    elif args.strategy == "rsi":
        strategy = RSIMeanReversionStrategy(args.symbol, cfg)
    elif args.strategy == "volume":
        strategy = VolumeBreakoutStrategy(args.symbol, cfg)
    else:
        log.error("Unknown strategy: %s", args.strategy)
        return
    
    # Run backtest
    log.info("Running backtest...")
    engine = BacktestEngine(strategy, cfg)
    trades = engine.run(df)
    
    # Analyze
    analyzer = BacktestAnalyzer(trades, args.symbol, cfg)
    analyzer.print_summary()
    
    if len(trades) > 0:
        print("\nEXITS BY REASON:")
        print(analyzer.exit_reason_stats())
    
    if args.save:
        analyzer.to_csv(args.save)
    else:
        analyzer.to_csv(f"logs/{args.symbol}_{args.strategy}_trades.csv")


if __name__ == "__main__":
    main()
