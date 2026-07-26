"""
Analyze backtest results: Sharpe, Sortino, drawdown, win rate, etc.
"""
import logging
from typing import Optional

import pandas as pd
import numpy as np

log = logging.getLogger("analysis")


class BacktestAnalyzer:
    def __init__(self, trades: list, symbol: str, cfg: dict):
        self.trades = trades
        self.symbol = symbol
        self.cfg = cfg
        self.df = pd.DataFrame([vars(t) for t in trades]) if trades else pd.DataFrame()
    
    def summary(self) -> dict:
        """All metrics in one dict."""
        if len(self.df) == 0:
            return {
                "symbol": self.symbol,
                "num_trades": 0,
                "message": "No trades generated",
            }
        
        pnl = self.df["net_pnl"]
        cumulative = pnl.cumsum()
        
        return {
            "symbol": self.symbol,
            "num_trades": len(self.df),
            "wins": len(self.df[self.df["net_pnl"] > 0]),
            "losses": len(self.df[self.df["net_pnl"] <= 0]),
            "win_rate_pct": len(self.df[self.df["net_pnl"] > 0]) / len(self.df) * 100,
            "total_pnl": round(pnl.sum(), 2),
            "avg_pnl": round(pnl.mean(), 2),
            "std_pnl": round(pnl.std(), 2),
            "sharpe": self._sharpe(),
            "sortino": self._sortino(),
            "profit_factor": self._profit_factor(),
            "max_drawdown": round(self._max_drawdown(cumulative), 2),
            "avg_r": round(self.df["r_multiple"].mean(), 2),
            "best_trade": round(pnl.max(), 2),
            "worst_trade": round(pnl.min(), 2),
            "avg_win": round(self.df[self.df["net_pnl"] > 0]["net_pnl"].mean(), 2) if len(self.df[self.df["net_pnl"] > 0]) > 0 else 0,
            "avg_loss": round(self.df[self.df["net_pnl"] <= 0]["net_pnl"].mean(), 2) if len(self.df[self.df["net_pnl"] <= 0]) > 0 else 0,
            "exits_target": len(self.df[self.df["exit_reason"] == "TARGET"]),
            "exits_sl": len(self.df[self.df["exit_reason"] == "SL"]),
            "exits_eod": len(self.df[self.df["exit_reason"] == "EOD"]),
        }
    
    def _sharpe(self, rf=0.0, periods_per_year=252 * 6.5 * 60 / 5) -> float:
        """
        Sharpe ratio. 
        rf = risk-free rate (assume 0).
        periods_per_year: 5-min bars in a trading year ≈ 252 days * 6.5 hours * 60 min / 5 min interval
        """
        if len(self.df) < 2:
            return 0.0
        pnl = self.df["net_pnl"]
        if pnl.std() == 0:
            return 0.0
        excess_return = pnl.mean() - rf
        return (excess_return / pnl.std()) * np.sqrt(periods_per_year)
    
    def _sortino(self, rf=0.0, periods_per_year=252 * 6.5 * 60 / 5) -> float:
        """Sortino ratio: only penalizes downside volatility."""
        if len(self.df) < 2:
            return 0.0
        pnl = self.df["net_pnl"]
        downside = pnl[pnl < 0].std()
        if downside == 0:
            return 0.0
        excess_return = pnl.mean() - rf
        return (excess_return / downside) * np.sqrt(periods_per_year)
    
    def _profit_factor(self) -> float:
        """Sum of wins / abs(sum of losses)."""
        wins = self.df[self.df["net_pnl"] > 0]["net_pnl"].sum()
        losses = abs(self.df[self.df["net_pnl"] <= 0]["net_pnl"].sum())
        if losses == 0:
            return float('inf') if wins > 0 else 0.0
        return wins / losses
    
    def _max_drawdown(self, equity_curve) -> float:
        """Max peak-to-trough drawdown."""
        cummax = equity_curve.cummax()
        drawdown = (equity_curve - cummax) / cummax.replace(0, 1e-9)
        return drawdown.min()
    
    def print_summary(self):
        """Pretty-print the summary."""
        s = self.summary()
        if "message" in s:
            print(f"\n{self.symbol}: {s['message']}")
            return
        
        print(f"""
╔════════════════════════════════════════════════════════════════╗
║  {self.symbol}: BACKTEST RESULTS                              ║
╚════════════════════════════════════════════════════════════════╝

TRADES
  Total:               {s['num_trades']}
  Wins / Losses:       {s['wins']} / {s['losses']}
  Win Rate:            {s['win_rate_pct']:.1f}%

P&L
  Total P&L:           ₹ {s['total_pnl']:,.0f}
  Avg per Trade:       ₹ {s['avg_pnl']:,.0f}
  Best / Worst:        ₹ {s['best_trade']:,.0f} / ₹ {s['worst_trade']:,.0f}
  Avg Win / Loss:      ₹ {s['avg_win']:,.0f} / ₹ {s['avg_loss']:,.0f}

RISK METRICS
  Sharpe Ratio:        {s['sharpe']:.2f}
  Sortino Ratio:       {s['sortino']:.2f}
  Max Drawdown:        {s['max_drawdown']:.2%}
  Profit Factor:       {s['profit_factor']:.2f}

SIGNAL QUALITY
  Avg R-multiple:      {s['avg_r']:.2f}
  Exits: Target/SL/EOD {s['exits_target']} / {s['exits_sl']} / {s['exits_eod']}

""")
    
    def to_csv(self, filename: str):
        """Save trades to CSV."""
        if len(self.df) == 0:
            print(f"No trades to save")
            return
        self.df.to_csv(filename, index=False)
        print(f"Wrote {len(self.df)} trades to {filename}")
    
    def exit_reason_stats(self) -> pd.DataFrame:
        """Breakdown by exit reason."""
        if len(self.df) == 0:
            return pd.DataFrame()
        return self.df.groupby("exit_reason")["net_pnl"].agg(["count", "sum", "mean"]).round(2)
