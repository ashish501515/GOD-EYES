"""Pure, testable indicator, rule, and position-sizing engine for the Crossover Screener."""
from __future__ import annotations

import datetime as dt
import math
from typing import Any, Dict, List, Optional
from zoneinfo import ZoneInfo

from screener_config import CFG, ScreenerConfig

IST = ZoneInfo(CFG.timezone)


def filter_completed_daily_candles(
    candles: List[Dict[str, Any]],
    now_ist: Optional[dt.datetime] = None,
) -> List[Dict[str, Any]]:
    """Return only completed daily candles (no look-ahead).

    On a weekday before 15:35 IST, today's daily candle is still forming and is dropped.
    """
    if not candles:
        return []
    now = (now_ist or dt.datetime.now(IST)).astimezone(IST)
    sorted_c = sorted(candles, key=lambda c: str(c.get("date", c.get("time", ""))))
    today_str = now.date().isoformat()
    market_closed = (now.hour, now.minute) >= (15, 35)
    out = []
    for c in sorted_c:
        d_str = str(c.get("date", c.get("time", "")))[:10]
        if d_str > today_str:
            continue
        if d_str == today_str and not market_closed:
            continue
        out.append(c)
    return out


def calc_ema(values: List[float], period: int) -> List[float]:
    if len(values) < period or period <= 0:
        return []
    k = 2.0 / (period + 1.0)
    ema = [sum(values[:period]) / float(period)]
    for v in values[period:]:
        ema.append((v - ema[-1]) * k + ema[-1])
    return ema


def calc_atr14(candles: List[Dict[str, Any]], period: int = 14) -> List[float]:
    if len(candles) < period + 1:
        return []
    trs = []
    for i in range(1, len(candles)):
        h = float(candles[i]["high"])
        l = float(candles[i]["low"])
        pc = float(candles[i - 1]["close"])
        trs.append(max(h - l, abs(h - pc), abs(l - pc)))
    if len(trs) < period:
        return []
    atr = [sum(trs[:period]) / float(period)]
    for tr in trs[period:]:
        atr.append((atr[-1] * (period - 1) + tr) / float(period))
    return atr


def calc_adx14(candles: List[Dict[str, Any]], period: int = 14) -> List[float]:
    if len(candles) < period * 2 + 1:
        return []
    plus_dm, minus_dm, trs = [], [], []
    for i in range(1, len(candles)):
        h = float(candles[i]["high"])
        l = float(candles[i]["low"])
        ph = float(candles[i - 1]["high"])
        pl = float(candles[i - 1]["low"])
        pc = float(candles[i - 1]["close"])
        up = h - ph
        dn = pl - l
        plus_dm.append(up if (up > dn and up > 0) else 0.0)
        minus_dm.append(dn if (dn > up and dn > 0) else 0.0)
        trs.append(max(h - l, abs(h - pc), abs(l - pc)))

    def _wilder_sum(arr: List[float], p: int) -> List[float]:
        res = [sum(arr[:p])]
        for v in arr[p:]:
            res.append(res[-1] - (res[-1] / p) + v)
        return res

    tr_s = _wilder_sum(trs, period)
    p_s = _wilder_sum(plus_dm, period)
    m_s = _wilder_sum(minus_dm, period)

    dxs = []
    for i in range(len(tr_s)):
        if tr_s[i] <= 0:
            dxs.append(0.0)
            continue
        pdi = 100.0 * (p_s[i] / tr_s[i])
        mdi = 100.0 * (m_s[i] / tr_s[i])
        denom = pdi + mdi
        dxs.append(0.0 if denom <= 0 else 100.0 * abs(pdi - mdi) / denom)

    if len(dxs) < period:
        return []
    adx = [sum(dxs[:period]) / float(period)]
    for dx in dxs[period:]:
        adx.append((adx[-1] * (period - 1) + dx) / float(period))
    return adx


def calc_gap_pct(ema20: float, ema50: float) -> float:
    return ((ema20 - ema50) / ema50) * 100.0 if ema50 > 0 else 0.0


def is_golden_cross(f_prev: float, s_prev: float, f_curr: float, s_curr: float) -> bool:
    return f_curr > s_curr and f_prev <= s_prev


def is_death_cross(f_prev: float, s_prev: float, f_curr: float, s_curr: float) -> bool:
    return f_curr < s_curr and f_prev >= s_prev


def size_trade(
    direction: str,
    signal_high: float,
    signal_low: float,
    atr14: float,
    capital: float,
    lot_size: Optional[int] = None,
    use_futures: bool = False,
    cfg: ScreenerConfig = CFG,
) -> Dict[str, Any]:
    """Compute entry, stop, 2R target, and position size for a crossover signal."""
    if atr14 <= 0 or capital <= 0:
        return {"entry": None, "stop": None, "target2R": None, "qty": 0, "status": "Invalid"}

    is_long = direction.upper() == "LONG"
    entry = signal_high if is_long else signal_low
    stop_dist = cfg.atr_stop_mult * atr14
    stop = (entry - stop_dist) if is_long else (entry + stop_dist)
    target2r = (entry + cfg.target_r_mult * stop_dist) if is_long else (entry - cfg.target_r_mult * stop_dist)

    risk_amt = capital * cfg.risk_per_trade
    raw_qty = math.floor(risk_amt / stop_dist) if stop_dist > 0 else 0
    max_affordable = math.floor(capital / entry) if entry > 0 else 0

    if use_futures:
        if not lot_size or lot_size <= 0:
            return {
                "entry": round(entry, 2),
                "stop": round(stop, 2),
                "target2R": round(target2r, 2),
                "qty": 0,
                "status": "No lot size",
            }
        # One lot risk check
        if lot_size * stop_dist > risk_amt:
            return {
                "entry": round(entry, 2),
                "stop": round(stop, 2),
                "target2R": round(target2r, 2),
                "qty": 0,
                "status": "Too large",
            }
        lots = math.floor(raw_qty / lot_size)
        qty = lots * lot_size
        if qty <= 0:
            return {
                "entry": round(entry, 2),
                "stop": round(stop, 2),
                "target2R": round(target2r, 2),
                "qty": 0,
                "status": "Too large",
            }
        return {
            "entry": round(entry, 2),
            "stop": round(stop, 2),
            "target2R": round(target2r, 2),
            "qty": int(qty),
            "status": f"OK ({lots} lot{'s' if lots != 1 else ''})",
        }

    # Cash shares (capped by available capital)
    qty = min(raw_qty, max_affordable)
    return {
        "entry": round(entry, 2),
        "stop": round(stop, 2),
        "target2R": round(target2r, 2),
        "qty": int(max(0, qty)),
        "status": "OK" if qty > 0 else "Too large",
    }


def evaluate_swing_golden(
    symbol: str,
    candles: List[Dict[str, Any]],
    nifty_ok_long: bool,
    nifty_ret_3m: float,
    capital: float,
    lot_size: Optional[int] = None,
    sector: str = "UNKNOWN",
    now_ist: Optional[dt.datetime] = None,
    cfg: ScreenerConfig = CFG,
) -> Optional[Dict[str, Any]]:
    """Evaluate Swing Golden Cross on completed daily candles only."""
    if not nifty_ok_long:
        return None
    done = filter_completed_daily_candles(candles, now_ist=now_ist)
    min_needed = cfg.ema_trend + cfg.ema_trend_slope_lookback + 5
    if len(done) < min_needed:
        return None

    closes = [float(c["close"]) for c in done]
    vols = [float(c.get("volume", 0.0)) for c in done]
    ema20_all = calc_ema(closes, cfg.ema_fast)
    ema50_all = calc_ema(closes, cfg.ema_slow)
    ema200_all = calc_ema(closes, cfg.ema_trend)
    atr_all = calc_atr14(done, cfg.atr_period)
    adx_all = calc_adx14(done, cfg.adx_period)

    if len(ema50_all) < 2 or len(ema200_all) <= cfg.ema_trend_slope_lookback or not atr_all or not adx_all:
        return None

    f_curr, f_prev = ema20_all[-1], ema20_all[-2]
    s_curr, s_prev = ema50_all[-1], ema50_all[-2]
    if not is_golden_cross(f_prev, s_prev, f_curr, s_curr):
        return None

    last = done[-1]
    close = float(last["close"])
    vol = float(last.get("volume", 0.0))
    avg_vol_20 = sum(vols[-21:-1]) / 20.0 if len(vols) >= 21 else 0.0
    if close <= cfg.min_price or avg_vol_20 <= cfg.min_avg_vol_20d:
        return None

    vol_ratio = (vol / avg_vol_20) if avg_vol_20 > 0 else 0.0
    if vol_ratio <= cfg.min_vol_ratio:
        return None

    ema200_curr = ema200_all[-1]
    ema200_20d_ago = ema200_all[-(cfg.ema_trend_slope_lookback + 1)]
    if not (close > ema200_curr and ema200_curr > ema200_20d_ago):
        return None

    adx14 = adx_all[-1]
    atr14 = atr_all[-1]
    if adx14 <= cfg.min_adx or abs(close - f_curr) > cfg.max_atr_from_ema20 * atr14:
        return None

    # 3-month relative strength vs Nifty 50
    if len(closes) <= cfg.rs_lookback_days:
        return None
    stock_ret_3m = ((close - closes[-(cfg.rs_lookback_days + 1)]) / closes[-(cfg.rs_lookback_days + 1)]) * 100.0
    rel_strength = stock_ret_3m - nifty_ret_3m
    if rel_strength <= 0:
        return None

    plan = size_trade(
        direction="LONG",
        signal_high=float(last["high"]),
        signal_low=float(last["low"]),
        atr14=atr14,
        capital=capital,
        lot_size=lot_size,
        use_futures=False,  # Swing longs may use cash shares
        cfg=cfg,
    )

    return {
        "symbol": symbol,
        "sector": sector,
        "price": round(close, 2),
        "ema20": round(f_curr, 2),
        "ema50": round(s_curr, 2),
        "gapPct": round(calc_gap_pct(f_curr, s_curr), 2),
        "volRatio": round(vol_ratio, 2),
        "adx14": round(adx14, 2),
        "atr14": round(atr14, 2),
        "relStrength": round(rel_strength, 2),
        "entry": plan["entry"],
        "stop": plan["stop"],
        "target2R": plan["target2R"],
        "lotSize": lot_size if lot_size else None,
        "margin": None,  # Not invented when provider doesn't expose it
        "qty": plan["qty"],
        "status": plan["status"],
        "signalTime": str(last.get("date", last.get("time", "")))[:10],
    }


def calc_session_vwap(candles_15m: List[Dict[str, Any]]) -> Optional[float]:
    if not candles_15m:
        return None
    last_day = str(candles_15m[-1].get("time", candles_15m[-1].get("date", "")))[:10]
    pv_sum = 0.0
    v_sum = 0.0
    for c in candles_15m:
        d = str(c.get("time", c.get("date", "")))[:10]
        if d != last_day:
            continue
        tp = (float(c["high"]) + float(c["low"]) + float(c["close"])) / 3.0
        vol = float(c.get("volume", 0.0))
        pv_sum += tp * vol
        v_sum += vol
    return (pv_sum / v_sum) if v_sum > 0 else None


def filter_completed_intraday_candles(
    candles: List[Dict[str, Any]],
    interval_minutes: int,
    now_ist: Optional[dt.datetime] = None,
) -> List[Dict[str, Any]]:
    if not candles:
        return []
    now = (now_ist or dt.datetime.now(IST)).astimezone(IST)
    sorted_c = sorted(candles, key=lambda c: str(c.get("time", c.get("date", ""))))
    out = []
    for c in sorted_c:
        raw_ts = str(c.get("time", c.get("date", "")))
        try:
            ts = dt.datetime.fromisoformat(raw_ts.replace("Z", "+00:00")).astimezone(IST)
        except Exception:
            continue
        if ts + dt.timedelta(minutes=interval_minutes) <= now:
            out.append(c)
    return out


def evaluate_swing_all(
    symbol: str,
    candles: List[Dict[str, Any]],
    nifty_ok_long: bool,
    nifty_ok_short: bool,
    nifty_ret_3m: float,
    capital: float,
    lot_size: Optional[int] = None,
    sector: str = "UNKNOWN",
    now_ist: Optional[dt.datetime] = None,
    cfg: ScreenerConfig = CFG,
) -> Dict[str, Optional[Dict[str, Any]]]:
    res: Dict[str, Optional[Dict[str, Any]]] = {
        "golden": None,
        "death": None,
        "approaching_golden": None,
        "approaching_death": None,
    }
    done = filter_completed_daily_candles(candles, now_ist=now_ist)
    min_needed = cfg.ema_trend + cfg.ema_trend_slope_lookback + 5
    if len(done) < min_needed:
        return res

    closes = [float(c["close"]) for c in done]
    vols = [float(c.get("volume", 0.0)) for c in done]
    ema20_all = calc_ema(closes, cfg.ema_fast)
    ema50_all = calc_ema(closes, cfg.ema_slow)
    ema200_all = calc_ema(closes, cfg.ema_trend)
    atr_all = calc_atr14(done, cfg.atr_period)
    adx_all = calc_adx14(done, cfg.adx_period)

    if len(ema50_all) < 5 or len(ema20_all) < 5 or len(ema200_all) <= cfg.ema_trend_slope_lookback or not atr_all or not adx_all:
        return res

    last = done[-1]
    close = float(last["close"])
    vol = float(last.get("volume", 0.0))
    avg_vol_20 = sum(vols[-21:-1]) / 20.0 if len(vols) >= 21 else 0.0
    if close <= cfg.min_price or avg_vol_20 <= cfg.min_avg_vol_20d:
        return res

    f_curr, f_prev = ema20_all[-1], ema20_all[-2]
    s_curr, s_prev = ema50_all[-1], ema50_all[-2]
    ema200_curr = ema200_all[-1]
    ema200_20d_ago = ema200_all[-(cfg.ema_trend_slope_lookback + 1)]
    atr14 = atr_all[-1]
    adx14 = adx_all[-1]
    vol_ratio = (vol / avg_vol_20) if avg_vol_20 > 0 else 0.0
    gap_curr = calc_gap_pct(f_curr, s_curr)
    gap_3ago = calc_gap_pct(ema20_all[-(cfg.swing_approach_slope_bars + 1)], ema50_all[-(cfg.swing_approach_slope_bars + 1)])

    if len(closes) <= cfg.rs_lookback_days:
        return res
    stock_ret_3m = ((close - closes[-(cfg.rs_lookback_days + 1)]) / closes[-(cfg.rs_lookback_days + 1)]) * 100.0
    rel_strength = stock_ret_3m - nifty_ret_3m
    ext_ok = abs(close - f_curr) <= cfg.max_atr_from_ema20 * atr14
    sig_time = str(last.get("date", last.get("time", "")))[:10]

    def _row(plan: Dict[str, Any], status_override: Optional[str] = None) -> Dict[str, Any]:
        return {
            "symbol": symbol,
            "sector": sector,
            "price": round(close, 2),
            "ema20": round(f_curr, 2),
            "ema50": round(s_curr, 2),
            "gapPct": round(gap_curr, 2),
            "volRatio": round(vol_ratio, 2),
            "adx14": round(adx14, 2),
            "atr14": round(atr14, 2),
            "relStrength": round(rel_strength, 2),
            "entry": plan.get("entry"),
            "stop": plan.get("stop"),
            "target2R": plan.get("target2R"),
            "lotSize": lot_size if lot_size else None,
            "margin": None,
            "qty": plan.get("qty", 0),
            "status": status_override or plan.get("status", "Watch"),
            "signalTime": sig_time,
        }

    watch_plan = {"entry": None, "stop": None, "target2R": None, "qty": 0}

    if nifty_ok_long and is_golden_cross(f_prev, s_prev, f_curr, s_curr) and close > ema200_curr and ema200_curr > ema200_20d_ago and vol_ratio > cfg.min_vol_ratio and adx14 > cfg.min_adx and ext_ok and rel_strength > 0:
        plan = size_trade("LONG", float(last["high"]), float(last["low"]), atr14, capital, lot_size, use_futures=False, cfg=cfg)
        res["golden"] = _row(plan)

    if nifty_ok_short and is_death_cross(f_prev, s_prev, f_curr, s_curr) and close < ema200_curr and ema200_curr < ema200_20d_ago and vol_ratio > cfg.min_vol_ratio and adx14 > cfg.min_adx and ext_ok and rel_strength < 0:
        plan = size_trade("SHORT", float(last["high"]), float(last["low"]), atr14, capital, lot_size, use_futures=True, cfg=cfg)
        res["death"] = _row(plan)

    if nifty_ok_long and (-cfg.swing_approach_gap_pct <= gap_curr <= 0.0) and gap_curr > gap_3ago and close > f_curr and close > ema200_curr and ext_ok and rel_strength > 0:
        res["approaching_golden"] = _row(watch_plan, "Watchlist")

    if nifty_ok_short and (0.0 <= gap_curr <= cfg.swing_approach_gap_pct) and gap_curr < gap_3ago and close < f_curr and close < ema200_curr and ext_ok and rel_strength < 0:
        res["approaching_death"] = _row(watch_plan, "Watchlist")

    return res


def evaluate_intraday_all(
    symbol: str,
    candles_15m: List[Dict[str, Any]],
    candles_1h: List[Dict[str, Any]],
    nifty_ok_long: bool,
    nifty_ok_short: bool,
    capital: float,
    lot_size: Optional[int] = None,
    sector: str = "UNKNOWN",
    now_ist: Optional[dt.datetime] = None,
    cfg: ScreenerConfig = CFG,
) -> Dict[str, Optional[Dict[str, Any]]]:
    res: Dict[str, Optional[Dict[str, Any]]] = {
        "golden": None,
        "death": None,
        "approaching_golden": None,
        "approaching_death": None,
    }
    c15 = filter_completed_intraday_candles(candles_15m, 15, now_ist=now_ist)
    c1h = filter_completed_intraday_candles(candles_1h, 60, now_ist=now_ist)
    if len(c15) < 60 or len(c1h) < 55:
        return res

    closes15 = [float(c["close"]) for c in c15]
    vols15 = [float(c.get("volume", 0.0)) for c in c15]
    ema20_15 = calc_ema(closes15, cfg.ema_fast)
    ema50_15 = calc_ema(closes15, cfg.ema_slow)
    atr_15 = calc_atr14(c15, cfg.atr_period)
    adx_15 = calc_adx14(c15, cfg.adx_period)

    closes1h = [float(c["close"]) for c in c1h]
    ema50_1h = calc_ema(closes1h, cfg.ema_slow)
    if len(ema50_15) < 5 or len(ema20_15) < 5 or not atr_15 or not ema50_1h:
        return res

    vwap = calc_session_vwap(c15)
    if vwap is None:
        return res

    last = c15[-1]
    close = float(last["close"])
    vol = float(last.get("volume", 0.0))
    avg_vol_20 = sum(vols15[-21:-1]) / 20.0 if len(vols15) >= 21 else 0.0
    if close <= cfg.min_price or avg_vol_20 <= 0:
        return res

    f_curr, f_prev = ema20_15[-1], ema20_15[-2]
    s_curr, s_prev = ema50_15[-1], ema50_15[-2]
    atr14 = atr_15[-1]
    adx14 = adx_15[-1] if adx_15 else 0.0
    vol_ratio = vol / avg_vol_20
    gap_curr = calc_gap_pct(f_curr, s_curr)
    gap_3ago = calc_gap_pct(ema20_15[-(cfg.intraday_approach_slope_bars + 1)], ema50_15[-(cfg.intraday_approach_slope_bars + 1)])
    ext_ok = abs(close - f_curr) <= cfg.max_atr_from_ema20 * atr14
    h1_close = closes1h[-1]
    h1_ema50 = ema50_1h[-1]
    sig_time = str(last.get("time", last.get("date", "")))[:16].replace("T", " ")

    def _row(plan: Dict[str, Any], status_override: Optional[str] = None) -> Dict[str, Any]:
        return {
            "symbol": symbol,
            "sector": sector,
            "price": round(close, 2),
            "ema20": round(f_curr, 2),
            "ema50": round(s_curr, 2),
            "gapPct": round(gap_curr, 2),
            "volRatio": round(vol_ratio, 2),
            "adx14": round(adx14, 2),
            "atr14": round(atr14, 2),
            "relStrength": round(((close - vwap) / vwap) * 100.0, 2),
            "entry": plan.get("entry"),
            "stop": plan.get("stop"),
            "target2R": plan.get("target2R"),
            "lotSize": lot_size if lot_size else None,
            "margin": None,
            "qty": plan.get("qty", 0),
            "status": status_override or plan.get("status", "Watch"),
            "signalTime": sig_time,
        }

    watch_plan = {"entry": None, "stop": None, "target2R": None, "qty": 0}

    if nifty_ok_long and is_golden_cross(f_prev, s_prev, f_curr, s_curr) and close > vwap and h1_close > h1_ema50 and vol_ratio > cfg.min_vol_ratio and ext_ok:
        plan = size_trade("LONG", float(last["high"]), float(last["low"]), atr14, capital, lot_size, use_futures=True, cfg=cfg)
        res["golden"] = _row(plan)

    if nifty_ok_short and is_death_cross(f_prev, s_prev, f_curr, s_curr) and close < vwap and h1_close < h1_ema50 and vol_ratio > cfg.min_vol_ratio and ext_ok:
        plan = size_trade("SHORT", float(last["high"]), float(last["low"]), atr14, capital, lot_size, use_futures=True, cfg=cfg)
        res["death"] = _row(plan)

    if nifty_ok_long and (-cfg.intraday_approach_gap_pct <= gap_curr <= 0.0) and gap_curr > gap_3ago and close > f_curr and close > vwap and h1_close > h1_ema50 and ext_ok:
        res["approaching_golden"] = _row(watch_plan, "Watchlist")

    if nifty_ok_short and (0.0 <= gap_curr <= cfg.intraday_approach_gap_pct) and gap_curr < gap_3ago and close < f_curr and close < vwap and h1_close < h1_ema50 and ext_ok:
        res["approaching_death"] = _row(watch_plan, "Watchlist")

    return res


# === GOLDEN CROSS V2 PATCH ===
def _rej(rejections: Optional[Dict[str, int]], key: str) -> None:
    if rejections is not None:
        rejections[key] = rejections.get(key, 0) + 1


def _find_recent_cross(
    ema_fast: List[float],
    ema_slow: List[float],
    lookback: int,
    direction: str = "golden",
) -> Optional[int]:
    """Compare aligned tails of fast and slow arrays; return offset from end (0 = latest bar), else None."""
    n = min(len(ema_fast), len(ema_slow))
    if n < 2:
        return None
    f = ema_fast[-n:]
    s = ema_slow[-n:]
    for back in range(0, min(max(1, int(lookback)), n - 1)):
        idx = n - 1 - back
        crossed = (
            is_golden_cross(f[idx - 1], s[idx - 1], f[idx], s[idx])
            if direction == "golden"
            else is_death_cross(f[idx - 1], s[idx - 1], f[idx], s[idx])
        )
        if crossed:
            return back
    return None


def _in_intraday_window(ts_str: str, start_hhmm: str = "09:45", end_hhmm: str = "14:30") -> bool:
    try:
        ts = dt.datetime.fromisoformat(str(ts_str).replace("Z", "+00:00")).astimezone(IST)
    except Exception:
        return False
    hhmm = ts.strftime("%H:%M")
    return start_hhmm <= hhmm <= end_hhmm


def _is_results_blocked(
    symbol: str,
    ref_date: dt.date,
    results_dates: Optional[Dict[str, str]],
    block_days: int = 3,
) -> bool:
    if not results_dates:
        return False
    raw = results_dates.get(symbol)
    if not raw:
        return False
    try:
        r_date = dt.date.fromisoformat(str(raw)[:10])
    except Exception:
        return False
    return 0 <= (r_date - ref_date).days <= block_days


def apply_sector_cap(rows: List[Dict[str, Any]], max_per_sector: int = 2):
    """Keep at most `max_per_sector` rows per sector (assumes rows are pre-sorted)."""
    kept: List[Dict[str, Any]] = []
    counts: Dict[str, int] = {}
    capped = 0
    for r in rows:
        sec = (r.get("sector") or "UNKNOWN").upper()
        if sec != "UNKNOWN" and counts.get(sec, 0) >= max_per_sector:
            capped += 1
            continue
        counts[sec] = counts.get(sec, 0) + 1
        kept.append(r)
    return kept, capped


def evaluate_swing_all(
    symbol: str,
    candles: List[Dict[str, Any]],
    nifty_ok_long: bool,
    nifty_ok_short: bool,
    nifty_ret_3m: float,
    capital: float,
    lot_size: Optional[int] = None,
    sector: str = "UNKNOWN",
    now_ist: Optional[dt.datetime] = None,
    cfg: ScreenerConfig = CFG,
    results_dates: Optional[Dict[str, str]] = None,
    rejections: Optional[Dict[str, int]] = None,
) -> Dict[str, Optional[Dict[str, Any]]]:
    res: Dict[str, Optional[Dict[str, Any]]] = {
        "golden": None,
        "death": None,
        "approaching_golden": None,
        "approaching_death": None,
    }
    done = filter_completed_daily_candles(candles, now_ist=now_ist)
    min_needed = cfg.ema_trend + cfg.ema_trend_slope_lookback + 5
    if len(done) < min_needed:
        _rej(rejections, "min_bars")
        return res

    closes = [float(c["close"]) for c in done]
    vols = [float(c.get("volume", 0.0)) for c in done]
    ema20_all = calc_ema(closes, cfg.ema_fast)
    ema50_all = calc_ema(closes, cfg.ema_slow)
    ema200_all = calc_ema(closes, cfg.ema_trend)
    atr_all = calc_atr14(done, cfg.atr_period)
    adx_all = calc_adx14(done, cfg.adx_period)

    if len(ema50_all) < 5 or len(ema20_all) < 5 or len(ema200_all) <= cfg.ema_trend_slope_lookback or not atr_all or not adx_all:
        _rej(rejections, "min_bars")
        return res

    last = done[-1]
    close = float(last["close"])
    vol = float(last.get("volume", 0.0))
    avg_vol_20 = sum(vols[-21:-1]) / 20.0 if len(vols) >= 21 else 0.0
    if close <= cfg.min_price or avg_vol_20 <= cfg.min_avg_vol_20d:
        _rej(rejections, "price_vol")
        return res

    f_curr, f_prev = ema20_all[-1], ema20_all[-2]
    s_curr, s_prev = ema50_all[-1], ema50_all[-2]
    ema200_curr = ema200_all[-1]
    ema200_20d_ago = ema200_all[-(cfg.ema_trend_slope_lookback + 1)]
    atr14 = atr_all[-1]
    adx14 = adx_all[-1]
    vol_ratio = (vol / avg_vol_20) if avg_vol_20 > 0 else 0.0
    gap_curr = calc_gap_pct(f_curr, s_curr)
    gap_3ago = calc_gap_pct(ema20_all[-(cfg.swing_approach_slope_bars + 1)], ema50_all[-(cfg.swing_approach_slope_bars + 1)])

    if len(closes) <= cfg.rs_lookback_days:
        _rej(rejections, "min_bars")
        return res
    stock_ret_3m = ((close - closes[-(cfg.rs_lookback_days + 1)]) / closes[-(cfg.rs_lookback_days + 1)]) * 100.0
    rel_strength = stock_ret_3m - nifty_ret_3m
    ext_ok = abs(close - f_curr) <= cfg.max_atr_from_ema20 * atr14
    sig_time = str(last.get("date", last.get("time", "")))[:10]
    lookback = max(getattr(cfg, "cross_lookback_bars", 10), 10)

    def _row(plan: Dict[str, Any], status_override: Optional[str] = None, bars_since: Optional[int] = None, vr: Optional[float] = None) -> Dict[str, Any]:
        return {
            "symbol": symbol,
            "sector": sector,
            "price": round(close, 2),
            "ema20": round(f_curr, 2),
            "ema50": round(s_curr, 2),
            "gapPct": round(gap_curr, 2),
            "volRatio": round(vr if vr is not None else vol_ratio, 2),
            "adx14": round(adx14, 2),
            "atr14": round(atr14, 2),
            "relStrength": round(rel_strength, 2),
            "barsSinceCross": bars_since,
            "entry": plan.get("entry"),
            "stop": plan.get("stop"),
            "target2R": plan.get("target2R"),
            "lotSize": lot_size if lot_size else None,
            "margin": None,
            "qty": plan.get("qty", 0),
            "status": status_override or plan.get("status", "Watch"),
            "signalTime": sig_time,
        }

    watch_plan = {"entry": None, "stop": None, "target2R": None, "qty": 0}

    # Golden Cross (3-bar lookback + cross-bar volume + entry/stop invalidation + results block)
    cross_idx = _find_recent_cross(ema20_all, ema50_all, lookback, direction="golden")
    if not nifty_ok_long:
        _rej(rejections, "nifty_regime")
    elif cross_idx is None:
        _rej(rejections, "no_recent_cross")
    elif f_curr <= s_curr:
        _rej(rejections, "ema_not_above")
    else:
        bars_since = (len(done) - 1) - cross_idx
        cross_bar = done[cross_idx]
        cross_high = float(cross_bar["high"])
        cross_low = float(cross_bar["low"])
        invalidated = any(
            float(b["high"]) > cross_high or float(b["low"]) < cross_low
            for b in done[cross_idx + 1:]
        )
        prev_20_vols = vols[max(0, cross_idx - 20):cross_idx]
        avg_vol_cross_20 = (sum(prev_20_vols) / len(prev_20_vols)) if len(prev_20_vols) == 20 else 0.0
        cross_vol_ratio = (float(cross_bar.get("volume", 0.0)) / avg_vol_cross_20) if avg_vol_cross_20 > 0 else 0.0
        ref_date = dt.date.fromisoformat(sig_time)

        if invalidated:
            _rej(rejections, "entry_or_stop_hit")
        elif _is_results_blocked(symbol, ref_date, results_dates, getattr(cfg, "results_block_days", 3)):
            _rej(rejections, "results_block")
        elif close <= ema200_curr:
            _rej(rejections, "ema200_below")
        elif ema200_curr <= ema200_20d_ago:
            _rej(rejections, "ema200_falling")
        elif cross_vol_ratio <= cfg.min_vol_ratio:
            _rej(rejections, "vol_ratio")
        elif adx14 <= cfg.min_adx:
            _rej(rejections, "adx")
        elif not ext_ok:
            _rej(rejections, "extension")
        elif rel_strength <= 0:
            _rej(rejections, "rel_strength")
        else:
            plan = size_trade("LONG", float(last["high"]), float(last["low"]), atr14, capital, lot_size, use_futures=False, cfg=cfg)
            res["golden"] = _row(plan, bars_since=bars_since, vr=cross_vol_ratio)

    # Death Cross
    dc_idx = _find_recent_cross(ema20_all, ema50_all, lookback, direction="death")
    if (
        nifty_ok_short
        and dc_idx is not None
        and f_curr < s_curr
        and close < ema200_curr
        and ema200_curr < ema200_20d_ago
        and vol_ratio > cfg.min_vol_ratio
        and adx14 > cfg.min_adx
        and ext_ok
        and rel_strength < 0
    ):
        plan = size_trade("SHORT", float(last["high"]), float(last["low"]), atr14, capital, lot_size, use_futures=True, cfg=cfg)
        res["death"] = _row(plan, bars_since=(len(done) - 1) - dc_idx)

    # Approaching Golden / Death
    if nifty_ok_long and (-cfg.swing_approach_gap_pct <= gap_curr <= 0.0) and gap_curr > gap_3ago and close > f_curr and close > ema200_curr and ext_ok and rel_strength > 0:
        res["approaching_golden"] = _row(watch_plan, "Watchlist")
    if nifty_ok_short and (0.0 <= gap_curr <= cfg.swing_approach_gap_pct) and gap_curr < gap_3ago and close < f_curr and close < ema200_curr and ext_ok and rel_strength < 0:
        res["approaching_death"] = _row(watch_plan, "Watchlist")

    return res


def evaluate_intraday_all(
    symbol: str,
    candles_15m: List[Dict[str, Any]],
    candles_1h: List[Dict[str, Any]],
    nifty_ok_long: bool,
    nifty_ok_short: bool,
    capital: float,
    lot_size: Optional[int] = None,
    sector: str = "UNKNOWN",
    now_ist: Optional[dt.datetime] = None,
    cfg: ScreenerConfig = CFG,
    avg_daily_vol_20d: Optional[float] = None,
    rejections: Optional[Dict[str, int]] = None,
) -> Dict[str, Optional[Dict[str, Any]]]:
    res: Dict[str, Optional[Dict[str, Any]]] = {
        "golden": None,
        "death": None,
        "approaching_golden": None,
        "approaching_death": None,
    }
    c15 = filter_completed_intraday_candles(candles_15m, 15, now_ist=now_ist)
    c1h = filter_completed_intraday_candles(candles_1h, 60, now_ist=now_ist)
    if len(c15) < 60 or len(c1h) < 55:
        _rej(rejections, "min_bars")
        return res

    closes15 = [float(c["close"]) for c in c15]
    vols15 = [float(c.get("volume", 0.0)) for c in c15]
    ema20_15 = calc_ema(closes15, cfg.ema_fast)
    ema50_15 = calc_ema(closes15, cfg.ema_slow)
    atr_15 = calc_atr14(c15, cfg.atr_period)
    adx_15 = calc_adx14(c15, cfg.adx_period)
    closes1h = [float(c["close"]) for c in c1h]
    ema50_1h = calc_ema(closes1h, cfg.ema_slow)

    if len(ema50_15) < 5 or len(ema20_15) < 5 or not atr_15 or not ema50_1h:
        _rej(rejections, "min_bars")
        return res

    vwap = calc_session_vwap(c15)
    if vwap is None:
        _rej(rejections, "vwap")
        return res

    last = c15[-1]
    close = float(last["close"])
    min_price = max(100.0, getattr(cfg, "min_price", 100.0))
    if close <= min_price or (avg_daily_vol_20d is not None and avg_daily_vol_20d <= getattr(cfg, "min_avg_vol_20d", 500_000.0)):
        _rej(rejections, "price_vol")
        return res

    raw_ts = str(last.get("time", last.get("date", "")))
    in_window = _in_intraday_window(
        raw_ts,
        getattr(cfg, "intraday_signal_start", "09:45"),
        getattr(cfg, "intraday_signal_end", "14:30"),
    )
    session_suffix = "" if in_window else " (After-Hrs)"

    avg_vol_20 = sum(vols15[-21:-1]) / 20.0 if len(vols15) >= 21 else 0.0
    vol_ratio = (float(last.get("volume", 0.0)) / avg_vol_20) if avg_vol_20 > 0 else 0.0
    f_curr, s_curr = ema20_15[-1], ema50_15[-1]
    atr14 = atr_15[-1]
    adx14 = adx_15[-1] if adx_15 else 0.0
    gap_curr = calc_gap_pct(f_curr, s_curr)
    gap_3ago = calc_gap_pct(
        ema20_15[-(cfg.intraday_approach_slope_bars + 1)],
        ema50_15[-(cfg.intraday_approach_slope_bars + 1)],
    )
    ext_ok = abs(close - f_curr) <= cfg.max_atr_from_ema20 * atr14
    h1_close = closes1h[-1]
    h1_ema50 = ema50_1h[-1]
    sig_time = raw_ts[:16].replace("T", " ")
    lookback = max(getattr(cfg, "cross_lookback_bars", 10), 10)

    def _row(plan: Dict[str, Any], status_text: str, bars_since: Optional[int] = None, vr: Optional[float] = None) -> Dict[str, Any]:
        return {
            "symbol": symbol,
            "sector": sector,
            "price": round(close, 2),
            "ema20": round(f_curr, 2),
            "ema50": round(s_curr, 2),
            "gapPct": round(gap_curr, 2),
            "volRatio": round(vr if vr is not None else vol_ratio, 2),
            "adx14": round(adx14, 2),
            "atr14": round(atr14, 2),
            "relStrength": round(((close - vwap) / vwap) * 100.0, 2),
            "barsSinceCross": bars_since,
            "entry": plan.get("entry"),
            "stop": plan.get("stop"),
            "target2R": plan.get("target2R"),
            "lotSize": lot_size if lot_size else None,
            "status": f"{status_text}{session_suffix}",
            "signalTime": sig_time,
        }

    def _cross_vol_ratio(cross_idx: int) -> float:
        prev_20 = vols15[max(0, cross_idx - 20):cross_idx]
        avg_v = (sum(prev_20) / len(prev_20)) if len(prev_20) >= 10 else 0.0
        return (float(c15[cross_idx].get("volume", 0.0)) / avg_v) if avg_v > 0 else 0.0

    watch_plan = {"entry": None, "stop": None, "target2R": None}

    # Golden Cross (symmetric: stop-breach only + soft counter-trend tag)
    g_back = _find_recent_cross(ema20_15, ema50_15, lookback, "golden")
    if g_back is not None and f_curr > s_curr:
        cross_idx = len(c15) - 1 - g_back
        cross_low = float(c15[cross_idx]["low"])
        stopped = any(float(b["low"]) < cross_low for b in c15[cross_idx + 1:])
        cvr = _cross_vol_ratio(cross_idx)
        if not stopped and close > vwap and h1_close > h1_ema50 and cvr > cfg.min_vol_ratio and ext_ok:
            plan = size_trade("LONG", float(last["high"]), float(last["low"]), atr14, capital, lot_size, use_futures=True, cfg=cfg)
            label = "Golden" if nifty_ok_long else "Golden (Counter)"
            res["golden"] = _row(plan, label, bars_since=g_back, vr=cvr)

    # Death Cross (symmetric: stop-breach only + soft counter-trend tag)
    d_back = _find_recent_cross(ema20_15, ema50_15, lookback, "death")
    if d_back is not None and f_curr < s_curr:
        cross_idx = len(c15) - 1 - d_back
        cross_high = float(c15[cross_idx]["high"])
        stopped = any(float(b["high"]) > cross_high for b in c15[cross_idx + 1:])
        cvr = _cross_vol_ratio(cross_idx)
        if not stopped and close < vwap and h1_close < h1_ema50 and cvr > cfg.min_vol_ratio and ext_ok:
            plan = size_trade("SHORT", float(last["high"]), float(last["low"]), atr14, capital, lot_size, use_futures=True, cfg=cfg)
            label = "Death" if nifty_ok_short else "Death (Counter)"
            res["death"] = _row(plan, label, bars_since=d_back, vr=cvr)

    # Approaching Golden / Death (soft counter-trend tag)
    if (-cfg.intraday_approach_gap_pct <= gap_curr < 0.0) and gap_curr > gap_3ago and close > f_curr and close > vwap and h1_close > h1_ema50 and ext_ok:
        res["approaching_golden"] = _row(watch_plan, "Watch" if nifty_ok_long else "Watch (Counter)")
    if (0.0 < gap_curr <= cfg.intraday_approach_gap_pct) and gap_curr < gap_3ago and close < f_curr and close < vwap and h1_close < h1_ema50 and ext_ok:
        res["approaching_death"] = _row(watch_plan, "Watch" if nifty_ok_short else "Watch (Counter)")

    return res


# === BALANCED 20/50/200 DMA PATCH ===
def _calc_sma(values: List[float], period: int) -> List[float]:
    if len(values) < period:
        return []
    out: List[float] = []
    window_sum = sum(values[:period])
    out.append(window_sum / period)
    for i in range(period, len(values)):
        window_sum += values[i] - values[i - period]
        out.append(window_sum / period)
    return out


def _find_recent_sma_cross(
    fast: List[float],
    slow: List[float],
    lookback: int = 3,
    direction: str = "golden",
) -> Optional[int]:
    """Compare aligned tails of fast and slow SMAs; return offset from end (0 = latest bar)."""
    n = min(len(fast), len(slow))
    if n < 2:
        return None
    f = fast[-n:]
    sl = slow[-n:]
    for back in range(0, min(lookback, n - 1)):
        idx = n - 1 - back
        if direction == "golden" and f[idx - 1] <= sl[idx - 1] and f[idx] > sl[idx]:
            return back
        if direction == "death" and f[idx - 1] >= sl[idx - 1] and f[idx] < sl[idx]:
            return back
    return None


def _is_results_blocked_soft(
    symbol: str,
    ref_date: dt.date,
    results_dates: Optional[Dict[str, str]],
    block_days: int = 1,
) -> bool:
    if not results_dates:
        return False
    raw = results_dates.get(symbol)
    if not raw:
        return False
    try:
        r_date = dt.date.fromisoformat(str(raw)[:10])
    except Exception:
        return False
    return 0 <= (r_date - ref_date).days <= block_days


def evaluate_swing_all(
    symbol: str,
    candles: List[Dict[str, Any]],
    nifty_ok_long: bool,
    nifty_ok_short: bool,
    nifty_ret_3m: float,
    capital: float,
    lot_size: Optional[int] = None,
    sector: str = "UNKNOWN",
    now_ist: Optional[dt.datetime] = None,
    cfg: ScreenerConfig = CFG,
    results_dates: Optional[Dict[str, str]] = None,
    rejections: Optional[Dict[str, int]] = None,
) -> Dict[str, Optional[Dict[str, Any]]]:
    res: Dict[str, Optional[Dict[str, Any]]] = {
        "golden": None,
        "death": None,
        "approaching_golden": None,
        "approaching_death": None,
    }
    done = filter_completed_daily_candles(candles, now_ist=now_ist)
    if len(done) < 205:
        if rejections is not None:
            rejections["min_bars"] = rejections.get("min_bars", 0) + 1
        return res

    closes = [float(c["close"]) for c in done]
    vols = [float(c.get("volume", 0.0)) for c in done]
    sma20 = _calc_sma(closes, 20)
    sma50 = _calc_sma(closes, 50)
    sma200 = _calc_sma(closes, 200)
    adx_all = calc_adx14(done, cfg.adx_period)
    atr_all = calc_atr14(done, cfg.atr_period)
    if len(sma20) < 5 or len(sma50) < 5 or not sma200:
        return res

    last = done[-1]
    close = float(last["close"])
    f_curr, s_curr, t_curr = sma20[-1], sma50[-1], sma200[-1]
    gap_curr = ((f_curr - s_curr) / s_curr) * 100.0 if s_curr else 0.0
    gap_prev = ((sma20[-2] - sma50[-2]) / sma50[-2]) * 100.0 if sma50[-2] else 0.0
    gap_3ago = ((sma20[-4] - sma50[-4]) / sma50[-4]) * 100.0 if sma50[-4] else 0.0
    avg_vol_20 = sum(vols[-21:-1]) / 20.0 if len(vols) >= 21 else 0.0
    vol_ratio = (vols[-1] / avg_vol_20) if avg_vol_20 > 0 else 0.0
    adx14 = adx_all[-1] if adx_all else 0.0
    atr14 = atr_all[-1] if atr_all else 0.0
    sig_time = str(last.get("date", last.get("time", "")))[:10]
    ref_date = dt.date.fromisoformat(sig_time)

    # 3M relative strength kept for display/sorting (no asymmetric hard block)
    if len(closes) > cfg.rs_lookback_days:
        stock_ret_3m = ((close - closes[-(cfg.rs_lookback_days + 1)]) / closes[-(cfg.rs_lookback_days + 1)]) * 100.0
        rel_strength = stock_ret_3m - nifty_ret_3m
    else:
        rel_strength = 0.0

    adx_ok = adx14 > 12.0
    results_ok = not _is_results_blocked_soft(symbol, ref_date, results_dates, block_days=1)
    lookback = max(getattr(cfg, "cross_lookback_bars", 10), 10)
    watch_plan = {"entry": None, "stop": None, "target2R": None}

    def _row(status: str, plan: Dict[str, Any], bars_since: Optional[int] = None) -> Dict[str, Any]:
        return {
            "symbol": symbol,
            "sector": sector,
            "price": round(close, 2),
            "ema20": round(f_curr, 2),    # 20 DMA
            "ema50": round(s_curr, 2),    # 50 DMA
            "ema200": round(t_curr, 2),   # 200 DMA
            "gapPct": round(gap_curr, 2),
            "volRatio": round(vol_ratio, 2),
            "adx14": round(adx14, 2),
            "atr14": round(atr14, 2),
            "relStrength": round(rel_strength, 2),
            "barsSinceCross": bars_since,
            "entry": plan.get("entry"),
            "stop": plan.get("stop"),
            "target2R": plan.get("target2R"),
            "lotSize": lot_size if lot_size else None,
            "status": status,
            "signalTime": sig_time,
        }

    # Golden Cross (above 200 DMA = confirmed; below 200 DMA = tagged Recovery / Rec/Fading)
    g_back = _find_recent_sma_cross(sma20, sma50, lookback=lookback, direction="golden")
    if g_back is not None and f_curr > s_curr and adx_ok and results_ok:
        plan = size_trade("LONG", float(last["high"]), float(last["low"]), atr14, capital, lot_size, use_futures=False, cfg=cfg)
        if close > t_curr:
            st = "Golden Cross" if nifty_ok_long else "Golden (Counter)"
        elif g_back == 0 or gap_curr >= gap_prev:
            st = "Golden (Recovery)"
        else:
            st = "Golden (Rec/Fading)"
        res["golden"] = _row(st, plan, bars_since=g_back)

    # Death Cross (kept strict below 200 DMA; directional SHORT entry/stop/2R)
    d_back = _find_recent_sma_cross(sma20, sma50, lookback=lookback, direction="death")
    if d_back is not None and f_curr < s_curr and close < t_curr and adx_ok and results_ok:
        plan = size_trade("SHORT", float(last["high"]), float(last["low"]), atr14, capital, lot_size, use_futures=True, cfg=cfg)
        st = "Death Cross" if nifty_ok_short else "Death (Counter)"
        res["death"] = _row(st, plan, bars_since=d_back)

    # Approaching Golden (tag below-200-DMA setups as Recovery instead of hiding them)
    if (-2.5 <= gap_curr < 0.0) and gap_curr > gap_3ago and results_ok:
        st = "Watchlist" if close > t_curr else "Watch (Recovery)"
        res["approaching_golden"] = _row(st, watch_plan)

    # Approaching Death (kept strict below 200 DMA)
    if (0.0 < gap_curr <= 2.5) and gap_curr < gap_3ago and close < t_curr and results_ok:
        res["approaching_death"] = _row("Watchlist", watch_plan)

    return res
