"""
Backtest engine: walk through historical candles, evaluate signals, simulate fills.
"""
from __future__ import annotations

import logging
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Optional

import pandas as pd

log = logging.getLogger("backtest")


@dataclass
class Trade:
    """One completed trade."""
    date: str
    symbol: str
    side: str  # BUY or SELL
    entry_bar: int  # index in df
    exit_bar: int
    entry_price: float
    exit_price: float
    qty: int
    entry_time: str
    exit_time: str
    exit_reason: str  # "TARGET", "SL", "EOD", "TIME_CUTOFF"
    pnl: float
    pnl_pct: float
    r_multiple: float  # (exit - entry) / (entry - sl)
    costs: float  # brokerage + slippage
    net_pnl: float  # pnl - costs


class Strategy(ABC):
    """Override this to define your signal."""
    
    def __init__(self, symbol: str, cfg: dict):
        self.symbol = symbol
        self.cfg = cfg
        
    @abstractmethod
    def on_bar(self, bar_idx: int, df: pd.DataFrame) -> Optional[dict]:
        """
        Called on every bar. You have access to df[0:bar_idx+1].
        
        Return None = no signal.
        Return dict like:
        {
            "side": "BUY" or "SELL",
            "entry": entry_price (float),
            "sl": stop_loss_price,
            "target": target_price,
            "reason": "ORB" or "RSI" or whatever
        }
        """
        pass


class BacktestEngine:
    def __init__(self, strategy: Strategy, cfg: dict):
        self.strat = strategy
        self.cfg = cfg
        self.trades: list[Trade] = []
        self.open_pos: Optional[dict] = None
    
    def _cost_per_trade(self, price: float) -> float:
        """Brokerage + slippage in rupees."""
        brokerage = price * self.cfg.get("brokerage_pct", 0.01) / 100  # 0.01% = ₹1 per ₹10k
        slippage = price * self.cfg.get("slippage_pct", 0.05) / 100      # 0.05% = ₹5 per ₹10k
        return (brokerage + slippage) * self.cfg.get("quantity", 1)
    
    def _check_exit(self, bar_idx: int, df: pd.DataFrame) -> Optional[str]:
        """Returns exit reason if position should close. None = hold."""
        if self.open_pos is None:
            return None
        
        bar = df.iloc[bar_idx]
        pos = self.open_pos
        
        # Check target
        if pos["side"] == "BUY":
            if bar["h"] >= pos["target"]:
                return "TARGET"
            if bar["l"] <= pos["sl"]:
                return "SL"
        else:  # SELL
            if bar["l"] <= pos["target"]:
                return "TARGET"
            if bar["h"] >= pos["sl"]:
                return "SL"
        
        # Check time cutoff (no holding past 3:30 PM IST)
        cutoff = self.cfg.get("exit_cutoff_time", "15:30")
        if hasattr(bar["ts"], "time"):
            bar_time = bar["ts"].time()
        else:
            bar_time = pd.Timestamp(bar["ts"]).time()
        if str(bar_time) >= cutoff:
            return "EOD"
        
        return None
    
    def _get_exit_price(self, exit_reason: str, bar: pd.Series, pos: dict) -> float:
        """What price did we exit at?"""
        if exit_reason == "TARGET":
            return pos["target"]
        elif exit_reason == "SL":
            return pos["sl"]
        elif exit_reason == "EOD":
            return float(bar["c"])
        else:
            return float(bar["c"])
    
    def run(self, df: pd.DataFrame) -> list[Trade]:
        """Run the backtest on df. Return list of completed trades."""
        log.info("%s: backtesting %d candles", self.strat.symbol, len(df))
        self.trades = []
        self.open_pos = None
        
        for bar_idx in range(len(df)):
            bar = df.iloc[bar_idx]
            
            # Check if we need to exit
            if self.open_pos is not None:
                exit_reason = self._check_exit(bar_idx, df)
                if exit_reason:
                    exit_price = self._get_exit_price(exit_reason, bar, self.open_pos)
                    self._close_trade(bar_idx, bar, exit_price, exit_reason, df)
                    self.open_pos = None
            
            # Check for new signal (only if no position)
            if self.open_pos is None:
                signal = self.strat.on_bar(bar_idx, df)
                if signal:
                    # Skip if signal entry is on last bar (can't trade it)
                    if bar_idx >= len(df) - 1:
                        continue
                    self._open_trade(bar_idx, bar, signal, df)
        
        # Force close any open position at the end
        if self.open_pos is not None:
            bar = df.iloc[-1]
            exit_price = float(bar["c"])
            self._close_trade(len(df) - 1, bar, exit_price, "EOD", df)
            self.open_pos = None
        
        return self.trades
    
    def _open_trade(self, bar_idx: int, bar: pd.Series, signal: dict, df: pd.DataFrame):
        """Open a position."""
        self.open_pos = {
            "entry_bar": bar_idx,
            "entry_price": signal.get("entry", float(bar["c"])),
            "sl": signal["sl"],
            "target": signal["target"],
            "side": signal["side"],
            "reason": signal.get("reason", "unknown"),
        }
    
    def _close_trade(self, bar_idx: int, bar: pd.Series, exit_price: float, 
                     exit_reason: str, df: pd.DataFrame):
        """Close and log a trade."""
        pos = self.open_pos
        entry_bar = df.iloc[pos["entry_bar"]]
        
        qty = self.cfg.get("quantity", 1)
        
        if pos["side"] == "BUY":
            gross_pnl = (exit_price - pos["entry_price"]) * qty
            risk = pos["entry_price"] - pos["sl"]
        else:  # SELL
            gross_pnl = (pos["entry_price"] - exit_price) * qty
            risk = pos["sl"] - pos["entry_price"]
        
        r_multiple = gross_pnl / qty / risk if risk > 0 else 0
        costs = self._cost_per_trade(pos["entry_price"]) + self._cost_per_trade(exit_price)
        net_pnl = gross_pnl - costs
        pnl_pct = (exit_price - pos["entry_price"]) / pos["entry_price"] * 100 if pos["side"] == "BUY" else (pos["entry_price"] - exit_price) / pos["entry_price"] * 100
        
        trade = Trade(
            date=str(bar["ts"].date()) if hasattr(bar["ts"], "date") else str(pd.Timestamp(bar["ts"]).date()),
            symbol=self.strat.symbol,
            side=pos["side"],
            entry_bar=pos["entry_bar"],
            exit_bar=bar_idx,
            entry_price=round(pos["entry_price"], 2),
            exit_price=round(exit_price, 2),
            qty=qty,
            entry_time=str(entry_bar["ts"].time()) if hasattr(entry_bar["ts"], "time") else str(pd.Timestamp(entry_bar["ts"]).time()),
            exit_time=str(bar["ts"].time()) if hasattr(bar["ts"], "time") else str(pd.Timestamp(bar["ts"]).time()),
            exit_reason=exit_reason,
            pnl=round(gross_pnl, 2),
            pnl_pct=round(pnl_pct, 3),
            r_multiple=round(r_multiple, 2),
            costs=round(costs, 2),
            net_pnl=round(net_pnl, 2),
        )
        self.trades.append(trade)
        log.debug("%s: %s %s @ %.2f -> %.2f (%.2f, %s)", 
                  self.strat.symbol, pos["side"], qty, pos["entry_price"], 
                  exit_price, net_pnl, exit_reason)
