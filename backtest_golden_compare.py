import json, pathlib
from screener_config import CFG
from screener_engine import calc_ema, _find_recent_cross

def backtest(disk_cache, lookback_bars=1, forward_bars=15):
    trades = []
    for key, candles in disk_cache.items():
        if not key.startswith("d|") or "Nifty 50" in key or len(candles) < 260:
            continue
        closes = [float(c["close"]) for c in candles]
        ema20 = calc_ema(closes, CFG.ema_fast)
        ema50 = calc_ema(closes, CFG.ema_slow)
        ema200 = calc_ema(closes, CFG.ema_trend)
        for i in range(230, len(candles) - forward_bars):
            cross_idx = _find_recent_cross(ema20[:i+1], ema50[:i+1], lookback_bars, "golden")
            if cross_idx is None or ema20[i] <= ema50[i] or closes[i] <= ema200[i]:
                continue
            entry, stop = float(candles[i]["high"]), float(candles[i]["low"])
            risk = entry - stop
            if risk <= 0:
                continue
            target = entry + 2.0 * risk
            outcome = None
            for j in range(i + 1, i + 1 + forward_bars):
                if float(candles[j]["low"]) <= stop:
                    outcome = -1.0; break
                if float(candles[j]["high"]) >= target:
                    outcome = 2.0; break
            trades.append(outcome if outcome is not None else (closes[i + forward_bars] - entry) / risk)
    n = len(trades)
    wins = sum(1 for r in trades if r > 0)
    avg_r = (sum(trades) / n) if n else 0.0
    print(f"BACKTEST lookback={lookback_bars} | signals={n} | win_rate={100*wins/n if n else 0:.1f}% | avg_R={avg_r:.2f}")

p = pathlib.Path("/tmp/gods_eye_candle_cache.json")
if p.exists():
    data = json.loads(p.read_text())
    backtest(data, 1)
    backtest(data, 3)
else:
    print("BACKTEST skipped: /tmp/gods_eye_candle_cache.json not created yet.")
