"""
Strategy implementations. Inherit from Strategy and override on_bar().
"""
from __future__ import annotations

import datetime as dt
from typing import Optional

import pandas as pd

from backtest_engine import Strategy


class ORBStrategy(Strategy):
    """
    Opening Range Breakout on 5-min candles.
    - Build range from 09:15-09:45
    - Enter on breakout with buffer
    - Exit at 15:30 (EOD)
    """
    
    def on_bar(self, bar_idx: int, df: pd.DataFrame) -> Optional[dict]:
        """Evaluate signal on bar_idx."""
        if bar_idx < 7:  # Need at least 6 bars of OR data (09:15-09:45 = 30 min / 5 min = 6)
            return None
        
        bar = df.iloc[bar_idx]
        bar_time = pd.Timestamp(bar["ts"]).time()
        
        # Only after 09:45 (opening range complete)
        or_end = dt.time(9, 45)
        entry_cutoff = dt.time(14, 30)
        if bar_time < or_end or bar_time >= entry_cutoff:
            return None
        
        # Build opening range from 09:15-09:45
        or_start = dt.time(9, 15)
        or_data = df[(df["ts"].dt.time >= or_start) & (df["ts"].dt.time < or_end)]
        
        if len(or_data) < 5:
            return None
        
        or_high = or_data["h"].max()
        or_low = or_data["l"].min()
        or_open = or_data.iloc[0]["o"]
        rng = (or_high - or_low) / or_open * 100
        
        # Apply range filter
        min_range = self.cfg.get("min_range_pct", 0.25)
        max_range = self.cfg.get("max_range_pct", 2.0)
        if not (min_range <= rng <= max_range):
            return None
        
        # Breakout logic
        buf_pct = self.cfg.get("buffer_pct", 0.05)
        buf = or_open * buf_pct / 100
        current = float(bar["c"])
        
        # Buy breakout
        if current > or_high + buf:
            return {
                "side": "BUY",
                "entry": or_high + buf,
                "sl": or_low,
                "target": or_high + (or_high - or_low) * self.cfg.get("rr_target", 1.5),
                "reason": "ORB_BUY",
            }
        # Sell breakout
        elif current < or_low - buf:
            return {
                "side": "SELL",
                "entry": or_low - buf,
                "sl": or_high,
                "target": or_low - (or_high - or_low) * self.cfg.get("rr_target", 1.5),
                "reason": "ORB_SELL",
            }
        
        return None


class RSIMeanReversionStrategy(Strategy):
    """
    RSI(14) mean reversion: oversold < 30 → buy, overbought > 70 → sell.
    Test on 5-min candles.
    """
    
    def on_bar(self, bar_idx: int, df: pd.DataFrame) -> Optional[dict]:
        """Evaluate RSI signal."""
        if bar_idx < 15:  # Need 14 + current for RSI
            return None
        
        bar = df.iloc[bar_idx]
        bar_time = pd.Timestamp(bar["ts"]).time()
        
        # Only trade 09:45 - 14:30
        if bar_time < dt.time(9, 45) or bar_time >= dt.time(14, 30):
            return None
        
        # Calculate RSI(14)
        closes = df.iloc[:bar_idx + 1]["c"].values
        rsi = self._rsi(closes, 14)
        
        if rsi is None:
            return None
        
        atr = self._atr(df.iloc[:bar_idx + 1], 14)
        current_price = float(bar["c"])
        
        # Oversold: buy
        if rsi < 30:
            return {
                "side": "BUY",
                "entry": current_price,
                "sl": current_price - atr,
                "target": current_price + atr * self.cfg.get("rr_target", 1.5),
                "reason": "RSI_OVERSOLD",
            }
        # Overbought: sell
        elif rsi > 70:
            return {
                "side": "SELL",
                "entry": current_price,
                "sl": current_price + atr,
                "target": current_price - atr * self.cfg.get("rr_target", 1.5),
                "reason": "RSI_OVERBOUGHT",
            }
        
        return None
    
    @staticmethod
    def _rsi(closes: list, period: int) -> Optional[float]:
        """Calculate RSI."""
        if len(closes) < period + 1:
            return None
        changes = pd.Series(closes).diff()
        gains = changes.clip(lower=0).rolling(window=period).mean()
        losses = -changes.clip(upper=0).rolling(window=period).mean()
        rs = gains / (losses + 1e-9)
        rsi = 100 - (100 / (1 + rs))
        return float(rsi.iloc[-1])
    
    @staticmethod
    def _atr(df: pd.DataFrame, period: int) -> float:
        """Calculate ATR (Average True Range)."""
        df = df.copy()
        df["hl"] = df["h"] - df["l"]
        df["hc"] = abs(df["h"] - df["c"].shift(1))
        df["lc"] = abs(df["l"] - df["c"].shift(1))
        df["tr"] = df[["hl", "hc", "lc"]].max(axis=1)
        atr = df["tr"].rolling(window=period).mean()
        return float(atr.iloc[-1]) if not pd.isna(atr.iloc[-1]) else 1.0


class VolumeBreakoutStrategy(Strategy):
    """
    Volume surge + breakout: when volume spikes and price breaks 20-SMA, enter.
    """
    
    def on_bar(self, bar_idx: int, df: pd.DataFrame) -> Optional[dict]:
        """Evaluate volume + breakout signal."""
        if bar_idx < 21:  # Need 20 for SMA
            return None
        
        bar = df.iloc[bar_idx]
        bar_time = pd.Timestamp(bar["ts"]).time()
        
        if bar_time < dt.time(9, 45) or bar_time >= dt.time(14, 30):
            return None
        
        # Calculate SMA(20) and volume MA(20)
        sma = df.iloc[:bar_idx + 1]["c"].rolling(20).mean().iloc[-1]
        vol_avg = df.iloc[:bar_idx + 1]["v"].rolling(20).mean().iloc[-1]
        
        current_price = float(bar["c"])
        current_vol = float(bar["v"])
        atr = self._atr(df.iloc[:bar_idx + 1], 14)
        
        vol_surge = current_vol > vol_avg * 1.5  # 50% above average
        
        # Buy: price above SMA + volume surge
        if vol_surge and current_price > sma:
            return {
                "side": "BUY",
                "entry": current_price,
                "sl": current_price - atr,
                "target": current_price + atr * self.cfg.get("rr_target", 1.5),
                "reason": "VOL_BREAKOUT_BUY",
            }
        # Sell: price below SMA + volume surge
        elif vol_surge and current_price < sma:
            return {
                "side": "SELL",
                "entry": current_price,
                "sl": current_price + atr,
                "target": current_price - atr * self.cfg.get("rr_target", 1.5),
                "reason": "VOL_BREAKOUT_SELL",
            }
        
        return None
    
    @staticmethod
    def _atr(df: pd.DataFrame, period: int) -> float:
        df = df.copy()
        df["hl"] = df["h"] - df["l"]
        df["hc"] = abs(df["h"] - df["c"].shift(1))
        df["lc"] = abs(df["l"] - df["c"].shift(1))
        df["tr"] = df[["hl", "hc", "lc"]].max(axis=1)
        atr = df["tr"].rolling(window=period).mean()
        return float(atr.iloc[-1]) if not pd.isna(atr.iloc[-1]) else 1.0
