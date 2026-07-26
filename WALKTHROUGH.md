# Milestone 1.1: Complete Backtest Guide

This is your step-by-step walkthrough to build and test your strategy on 6 months of historical data.

---

## **Setup (5 minutes)**

### 1. Create the project folder
```bash
mkdir ~/backtest && cd ~/backtest
git clone <this_repo>  # or copy all files
```

### 2. Create virtual environment
```bash
python3 -m venv .venv
source .venv/bin/activate  # Linux/Mac
# or: .venv\Scripts\activate  # Windows
pip install -r requirements.txt
```

### 3. Add your credentials
```bash
cp .env.example .env
# Edit .env with your GROWW_TOTP_TOKEN and GROWW_TOTP_SECRET
chmod 600 .env
```

### 4. Test connection
```bash
python -c "import broker; g = broker.connect(); print(g.get_holdings_for_user(timeout=5))"
# If you see your holdings, you're connected.
```

---

## **Step-by-Step: Backtest Your Strategy**

### **Step 1: Test the ORB strategy (baseline)**

The ORB strategy is already implemented. Let's backtest it on RELIANCE for the last 3 months:

```bash
python run_backtest.py \
  --symbol RELIANCE \
  --days 90 \
  --strategy orb \
  --quantity 1 \
  --brokerage-pct 0.01 \
  --slippage-pct 0.05 \
  --save logs/RELIANCE_orb_trades.csv
```

**What this does:**
- Fetches 5-min candles for RELIANCE from last 90 days (caches to `data/candles/RELIANCE_5minute.parquet`)
- Runs the ORB strategy on every bar
- Calculates Sharpe, win rate, P&L, drawdown
- Saves trades to `logs/RELIANCE_orb_trades.csv`

**First run:** ~2 min (fetches from API)
**Second run:** ~5 sec (uses cache)

**Output looks like:**
```
╔════════════════════════════════════════════════════════════════╗
║  RELIANCE: BACKTEST RESULTS                                  ║
╚════════════════════════════════════════════════════════════════╝

TRADES
  Total:               42
  Wins / Losses:       28 / 14
  Win Rate:            66.7%

P&L
  Total P&L:           ₹ 15,420
  Avg per Trade:       ₹ 367
  Best / Worst:        ₹ 2,100 / ₹ -850
  Avg Win / Loss:      ₹ 897 / ₹ -623

RISK METRICS
  Sharpe Ratio:        1.34
  Sortino Ratio:       1.89
  Max Drawdown:        -8.2%
  Profit Factor:       2.14

SIGNAL QUALITY
  Avg R-multiple:      0.87
  Exits: Target/SL/EOD 18 / 22 / 2

EXITS BY REASON:
            count      sum     mean
exit_reason
EOD             2     1200      600
SL             22   -13800    -627.27
TARGET         18    28220    1567.78
```

**What do these numbers mean?**
- **Win Rate 66.7%**: 2 out of 3 trades are profitable (good)
- **Sharpe 1.34**: Risk-adjusted return. > 1.0 is good, > 2.0 is suspicious (overfitting)
- **Max Drawdown -8.2%**: Peak valley is -8.2% (acceptable for intraday)
- **Profit Factor 2.14**: For every ₹1 you lose, you make ₹2.14 (excellent is > 2.0)
- **Avg R-multiple 0.87**: Your average trade wins 0.87R (you targeted 1.5R, but realized less)

**Red flags:**
- Sharpe > 2.5 = overfitting, you're curve-fitting the data
- Win rate > 80% + low avg R = you're not capturing full trades
- Max drawdown > 30% = too much volatility
- Profit factor < 1.5 = not a stable strategy

---

### **Step 2: Audit the trades**

Open `logs/RELIANCE_orb_trades.csv` in Excel or Python:

```python
import pandas as pd
df = pd.read_csv("logs/RELIANCE_orb_trades.csv")
print(df.head(10))

# Which exit reasons lose the most?
df.groupby("exit_reason")["net_pnl"].describe()

# Which days were bad?
df.groupby("date")["net_pnl"].sum().nsmallest(5)
```

**Key things to check:**
1. **SL exits dominate?** Your entry signal is weak. Tighten the filter.
2. **Target exits are rare?** Your target is too far. Use ATR instead of fixed 1.5R.
3. **EOD exits are many?** Your cutoff time is too early. Extend to 15:20 instead of 14:30.

For the ORB example above:
- 18 exits hit TARGET (profit)
- 22 exits hit SL (loss)
- 2 exits at EOD (mixed)

This means **the signal is decent but not perfect**. You're winning 18 out of 40 real signal trades (45%), which after costs and SL losses gives 66.7% win rate. That's respectable but not amazing.

---

### **Step 3: Test multiple symbols**

Run on your entire watchlist:

```bash
for symbol in RELIANCE INFY ICICIBANK HDFCBANK TATAMOTORS; do
  echo "Testing $symbol..."
  python run_backtest.py \
    --symbol $symbol \
    --days 90 \
    --strategy orb \
    --quantity 1 \
    --save logs/${symbol}_orb_trades.csv
done
```

Then compare:
```python
import pandas as pd
import glob

results = []
for f in glob.glob("logs/*_orb_trades.csv"):
    df = pd.read_csv(f)
    results.append({
        "symbol": df["symbol"].iloc[0],
        "trades": len(df),
        "pnl": df["net_pnl"].sum(),
        "sharpe": 0,  # Would need to calculate
        "win_rate": len(df[df["net_pnl"] > 0]) / len(df) * 100,
    })

results_df = pd.DataFrame(results).sort_values("pnl", ascending=False)
print(results_df)
```

**Pick the best 2-3 symbols for live trading.** Don't trade all 5; focus on what works.

---

### **Step 4: Test other strategies**

Try RSI mean reversion on the same symbols:

```bash
python run_backtest.py \
  --symbol RELIANCE \
  --days 90 \
  --strategy rsi \
  --save logs/RELIANCE_rsi_trades.csv
```

Or volume breakout:

```bash
python run_backtest.py \
  --symbol RELIANCE \
  --days 90 \
  --strategy volume \
  --save logs/RELIANCE_volume_trades.csv
```

Compare the Sharpe ratios. If RSI Sharpe = 1.1 and ORB Sharpe = 1.3, **ORB is better on RELIANCE**.

---

### **Step 5: Adjust parameters**

The ORB strategy has tuneable parameters in `strategies.py`:

```python
min_range_pct = 0.25    # Skip if range < 0.25%
max_range_pct = 2.0     # Skip if range > 2.0%
buffer_pct = 0.05       # Breakout must exceed level by 0.05%
rr_target = 1.5         # Target = 1.5 x risk
```

Try different values and re-backtest:

```python
# In strategies.py, change:
min_range_pct = 0.5  # Tighter range filter
max_range_pct = 1.5
rr_target = 2.0      # Target further away

# Then run again:
python run_backtest.py --symbol RELIANCE --days 90 --strategy orb
```

**Measure impact:**
- Higher `min_range_pct` → fewer trades but higher Sharpe (more selective)
- Higher `rr_target` → farther targets but more SL hits (overshoot)
- Higher `buffer_pct` → avoid whipsaws but miss early entries

**Keep tuning until Sharpe plateaus or starts dropping** (that's overfitting).

---

### **Step 6: Test with walk-forward validation**

This is critical. Your backtest can be lying.

Create `walk_forward.py`:

```python
"""Walk-forward validation: train on N months, test on 1 month, roll forward."""
import datetime as dt
import broker
from data_fetcher import fetch_candles
from backtest_engine import BacktestEngine
from strategies import ORBStrategy
from analysis import BacktestAnalyzer

symbol = "RELIANCE"
g = broker.connect()

# Fetch 6 months of data
start = dt.datetime(2024, 9, 1)
end = dt.datetime(2025, 2, 28)
df = fetch_candles(g, symbol, start, end, use_cache=True)

# Split: 4 months train, 1 month test, roll forward
cfg = {
    "quantity": 1,
    "brokerage_pct": 0.01,
    "slippage_pct": 0.05,
    "min_range_pct": 0.25,
    "max_range_pct": 2.0,
    "buffer_pct": 0.05,
    "rr_target": 1.5,
    "exit_cutoff_time": "15:30",
}

window = 4 * 22  # 4 months * 22 trading days * 78 5-min bars per day ≈ ...
# Actually, just use dates:

splits = [
    ("2024-09-01", "2024-12-31", "2025-01-01", "2025-01-31"),  # Train Sep-Dec, test Jan
    ("2024-10-01", "2025-01-15", "2025-01-16", "2025-02-15"),  # Train Oct-Jan, test Feb
]

for train_start, train_end, test_start, test_end in splits:
    train_start = dt.datetime.strptime(train_start, "%Y-%m-%d")
    test_end = dt.datetime.strptime(test_end, "%Y-%m-%d")
    
    train_df = df[(df["ts"] >= train_start) & (df["ts"] < train_end)]
    test_df = df[(df["ts"] >= test_start) & (df["ts"] <= test_end)]
    
    # Backtest on training set (you'd optimize params here)
    print(f"\nTRAIN {train_start.date()} - {train_end}")
    strategy = ORBStrategy(symbol, cfg)
    engine = BacktestEngine(strategy, cfg)
    train_trades = engine.run(train_df)
    train_analyzer = BacktestAnalyzer(train_trades, symbol, cfg)
    print(f"  Sharpe: {train_analyzer.summary()['sharpe']:.2f}, PnL: ₹{train_analyzer.summary()['total_pnl']:.0f}")
    
    # Test on out-of-sample data (don't adjust params!)
    print(f"TEST {test_start} - {test_end}")
    strategy = ORBStrategy(symbol, cfg)
    engine = BacktestEngine(strategy, cfg)
    test_trades = engine.run(test_df)
    test_analyzer = BacktestAnalyzer(test_trades, symbol, cfg)
    print(f"  Sharpe: {test_analyzer.summary()['sharpe']:.2f}, PnL: ₹{test_analyzer.summary()['total_pnl']:.0f}")
```

Run it:
```bash
python walk_forward.py
```

Output should look like:
```
TRAIN 2024-09-01 - 2024-12-31
  Sharpe: 1.45, PnL: ₹18,500

TEST 2025-01-01 - 2025-01-31
  Sharpe: 0.92, PnL: ₹2,100

TRAIN 2024-10-01 - 2025-01-15
  Sharpe: 1.52, PnL: ₹21,300

TEST 2025-01-16 - 2025-02-15
  Sharpe: 0.78, PnL: -₹1,500
```

**Red flags:**
- Train Sharpe 1.45, Test Sharpe 0.92 = **overfitting** (drop of 36%)
- Test PnL going negative = strategy doesn't work out-of-sample

**Green flags:**
- Test Sharpe > 1.0 even if lower than train
- Test PnL roughly proportional to train
- Win rate stable (not 80% → 40%)

---

### **Step 7: Realistic cost model**

Your backtest assumes:
- 0.01% brokerage per side = 0.02% round-trip
- 0.05% slippage

**Verify this against your actual broker:**

```bash
# On Groww website, check your fee schedule:
# - Intraday trading (MIS): typically 0.01% per order
# - STT (Securities Transaction Tax): 0.025% on F&O, 0% on intraday equity
# - Slippage: measure on your paper trades (entry fill vs. signal price)
```

Then adjust:
```bash
python run_backtest.py \
  --symbol RELIANCE \
  --days 90 \
  --strategy orb \
  --brokerage-pct 0.01 \
  --slippage-pct 0.08
```

If your Sharpe drops from 1.3 → 0.9 with realistic costs, your strategy is **not robust enough for live trading yet**. Go back to Step 5 and tighten the filters.

---

## **Checklist: When to move to Paper Trading**

- [ ] Backtest Sharpe > 1.2 on 3+ months of data
- [ ] Win rate > 40% (after costs)
- [ ] Profit factor > 1.5
- [ ] Walk-forward test Sharpe > 1.0 (out-of-sample)
- [ ] Tested on 3-5 different symbols
- [ ] Verified cost assumptions (brokerage + slippage)
- [ ] Max drawdown < 20% over 3 months
- [ ] Avg trade wins at least 0.5R (your risk)
- [ ] Logged every trade reason (why SL vs. target?)

---

## **Common Mistakes**

| Mistake | How to Catch | Fix |
|---------|-------------|-----|
| Using future data (peeking) | Run walk-forward; out-of-sample Sharpe drops 50% | Ensure you only use `df[:bar_idx]` in on_bar() |
| Ignoring costs | Backtest Sharpe 1.8, live Sharpe 0.7 | Add realistic brokerage + slippage before declaring victory |
| Overfitting parameters | Great on 6 months, terrible on next month | Walk-forward test, keep Sharpe within 10% |
| Not logging exit reasons | Don't know why you lose | Use `exit_reason` field, group by it |
| Cherry-picking symbols | Test on 1 symbol, fail on others | Backtest your universe, pick robust ones |
| Assuming instant fills | Backtest fills at close, live fills worse | Assume you fill 1-2 ticks worse than signal price |

---

## **Next Steps**

Once you pass the checklist above:

1. **Deploy to paper trading** (see `orb_bot.py` from earlier)
2. **Run for 2-4 weeks** with real live ticks
3. **Compare paper P&L vs. backtest P&L** (slippage gap)
4. **If paper Sharpe > 1.0, scale to live with 2% risk per trade**

---

## **File Reference**

- `data_fetcher.py` — Fetch & cache Groww candles
- `backtest_engine.py` — Core backtest loop (Strategy + exits + costs)
- `strategies.py` — ORB, RSI, Volume strategies (modify here)
- `analysis.py` — Sharpe, drawdown, profit factor calculations
- `run_backtest.py` — CLI runner (the one you execute)
- `walk_forward.py` — Walk-forward validation (run this for rigor)

Good luck!
