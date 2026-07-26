"""
Fetch historical candles from Groww in 30-day chunks (the API limit for 5-min data).
Cache locally in Parquet so you never re-fetch the same data.
"""
from __future__ import annotations

import datetime as dt
import logging
import pathlib
import time

import pandas as pd
from growwapi import GrowwAPI
from growwapi.groww.exceptions import GrowwAPIException

log = logging.getLogger("data")

DATA_DIR = pathlib.Path("data/candles")
DATA_DIR.mkdir(parents=True, exist_ok=True)

CANDLE_COLUMNS = ["ts", "o", "h", "l", "c", "v", "oi"]


def _cache_key(symbol: str, interval: str) -> str:
    """File name for a symbol + interval. E.g., RELIANCE_5minute.parquet"""
    return f"{symbol}_{interval}.parquet"


def _fetch_chunk(g: GrowwAPI, symbol: str, start: dt.datetime, end: dt.datetime, 
                 interval: str) -> list[list]:
    """Fetch one chunk. Returns raw list of [ts, o, h, l, c, v, oi]."""
    groww_symbol = f"NSE-{symbol}"
    try:
        r = g.get_historical_candles(
            exchange="NSE",
            segment="CASH",
            groww_symbol=groww_symbol,
            start_time=start.strftime("%Y-%m-%d %H:%M:%S"),
            end_time=end.strftime("%Y-%m-%d %H:%M:%S"),
            candle_interval=interval,
        )
        return r.get("candles") or []
    except GrowwAPIException as e:
        # 401/403 mean every subsequent chunk will fail the same way - don't swallow
        # them as "no data", or the backtest silently produces zero candles with no
        # indication that the real problem is auth/permissions, not an empty range.
        if e.code in ("401", "403"):
            raise
        log.error("%s %s-%s: %s", symbol, start.date(), end.date(), e)
        return []
    except Exception as e:
        log.error("%s %s-%s: %s", symbol, start.date(), end.date(), e)
        return []


def fetch_candles(g: GrowwAPI, symbol: str, start: dt.datetime, end: dt.datetime, 
                  interval: str = "5minute", use_cache: bool = True) -> pd.DataFrame:
    """
    Fetch candles for a symbol between start and end.
    Auto-chunks into 30-day requests and caches locally.
    
    Args:
        g: GrowwAPI instance
        symbol: Trading symbol (e.g., "RELIANCE")
        start: Start datetime (inclusive)
        end: End datetime (inclusive)
        interval: "1minute", "5minute", "15minute", "1hour", etc.
        use_cache: If True, load cached data and only fetch missing ranges
    
    Returns:
        DataFrame with columns: ts, o, h, l, c, v, oi (open interest, may be None)
    """
    cache_file = DATA_DIR / _cache_key(symbol, interval)
    existing = pd.DataFrame(columns=CANDLE_COLUMNS)
    
    # Load existing cache
    if use_cache and cache_file.exists():
        try:
            existing = pd.read_parquet(cache_file)
            existing["ts"] = pd.to_datetime(existing["ts"])
            log.info("%s: loaded %d cached candles", symbol, len(existing))
        except Exception as e:
            log.warning("%s: cache corrupt (%s), will refetch", symbol, e)
    
    # Figure out what ranges are missing
    if len(existing) > 0:
        cached_start = existing["ts"].min()
        cached_end = existing["ts"].max()
        # Only fetch before cached_start or after cached_end
        ranges_to_fetch = []
        if start < cached_start:
            ranges_to_fetch.append((start, min(cached_start - dt.timedelta(seconds=1), end)))
        if end > cached_end:
            ranges_to_fetch.append((max(cached_end + dt.timedelta(seconds=1), start), end))
    else:
        ranges_to_fetch = [(start, end)]
    
    all_rows = []
    for fetch_start, fetch_end in ranges_to_fetch:
        log.info("%s: fetching %s to %s", symbol, fetch_start.date(), fetch_end.date())
        
        # Chunk into 30-day windows
        cur = fetch_start
        while cur < fetch_end:
            chunk_end = min(cur + dt.timedelta(days=29), fetch_end)
            rows = _fetch_chunk(g, symbol, cur, chunk_end, interval)
            all_rows.extend(rows)
            cur = chunk_end + dt.timedelta(seconds=1)
            time.sleep(0.2)  # Rate limit
    
    # Combine cache + new data
    if all_rows:
        new_df = pd.DataFrame(all_rows, columns=["ts", "o", "h", "l", "c", "v", "oi"])
        new_df["ts"] = pd.to_datetime(new_df["ts"])
        df = pd.concat([existing, new_df], ignore_index=True)
    else:
        df = existing
    
    # Clean up
    df = df.drop_duplicates("ts").sort_values("ts").reset_index(drop=True)
    
    # Save cache
    if len(df) > 0 and use_cache:
        df.to_parquet(cache_file, index=False)
        log.info("%s: cached %d candles to %s", symbol, len(df), cache_file)
    
    return df
