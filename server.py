from datetime import datetime, timezone, timedelta
from typing import Dict, Any, List
import math

from pathlib import Path
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
import yfinance as yf

BASE_DIR = Path(__file__).resolve().parent

app = FastAPI(title="God's Eye Local Observer API")
ASSETS_DIR = Path(__file__).resolve().parent / "assets"
if ASSETS_DIR.is_dir():
    app.mount("/assets", StaticFiles(directory=str(ASSETS_DIR)), name="assets")

@app.get("/")
def serve_dashboard():
    return FileResponse(BASE_DIR / "gods-eye-observer.html")


app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

IST = timezone(timedelta(hours=5, minutes=30))

# Maps each Observer card to a Yahoo Finance symbol
SYMBOL_MAP: List[Dict[str, str]] = [
    {"symbol": "NIFTY", "yf": "^NSEI", "note": "NSE Nifty 50 index momentum"},
    {"symbol": "SENSEX", "yf": "^BSESN", "note": "BSE Sensex index momentum"},
    {"symbol": "BANKNIFTY", "yf": "^NSEBANK", "note": "Nifty Bank index momentum"},
    {"symbol": "GOLD", "yf": "GC=F", "note": "Gold futures global trend"},
    {"symbol": "SILVER", "yf": "SI=F", "note": "Silver futures global trend"},
    {"symbol": "CRUDEOIL", "yf": "CL=F", "note": "WTI crude oil price action"},
    {"symbol": "BITCOIN", "yf": "BTC-USD", "note": "Bitcoin spot momentum"},
    {"symbol": "NASDAQ", "yf": "^IXIC", "note": "Nasdaq Composite trend"},
    {"symbol": "DJI", "yf": "^DJI", "note": "Dow Jones Industrial Average"},
    {"symbol": "GLOBALRISK", "yf": "^INDIAVIX", "note": "Volatility / risk gauge (inverted)"},
]


def clamp(val: float, low: float, high: float) -> float:
    return max(low, min(high, val))


def regime_from_score(score: float) -> str:
    if score >= 7.0:
        return "EXTREMELY BULLISH"
    if score >= 2.5:
        return "BULLISH"
    if score > -2.5:
        return "NEUTRAL"
    if score > -7.0:
        return "BEARISH"
    return "EXTREMELY BEARISH"


_SNAPSHOT_CACHE: Dict[str, Any] = {"ts": 0.0, "payload": None}
_MCX_CRUDE_CACHE: Dict[str, Any] = {"ts": 0.0, "key": None, "symbol": None}


def _get_upstox_token_for_snapshot() -> str:
    for env_k in ("UPSTOX_ACCESS_TOKEN", "UPSTOX_TOKEN", "ACCESS_TOKEN"):
        v = os.environ.get(env_k, "").strip()
        if v:
            return v
    for fname in (".env", "upstox_token.txt", "token.txt", "config.json"):
        fp = Path(fname)
        if fp.exists():
            txt = fp.read_text(encoding="utf-8", errors="ignore").strip()
            if fname.endswith(".json"):
                try:
                    d = json.loads(txt)
                    for k in ("access_token", "UPSTOX_ACCESS_TOKEN", "token"):
                        if d.get(k):
                            return str(d[k]).strip()
                except Exception:
                    pass
            elif "=" in txt:
                for line in txt.splitlines():
                    if line.strip().startswith(("UPSTOX_ACCESS_TOKEN=", "UPSTOX_TOKEN=", "ACCESS_TOKEN=")):
                        return line.split("=", 1)[1].strip().strip('"\'')
            elif len(txt) > 20 and "\n" not in txt:
                return txt
    # Also inspect any module-level token variable already loaded in server.py
    for gname in ("UPSTOX_ACCESS_TOKEN", "ACCESS_TOKEN", "UPSTOX_TOKEN"):
        val = globals().get(gname)
        if isinstance(val, str) and len(val.strip()) > 20:
            return val.strip()
    return ""


def _resolve_active_mcx_crude_key() -> tuple[str, str]:
    now = time.time()
    if _MCX_CRUDE_CACHE["key"] and (now - _MCX_CRUDE_CACHE["ts"]) < 3600:
        return _MCX_CRUDE_CACHE["key"], _MCX_CRUDE_CACHE["symbol"]

    url = "https://assets.upstox.com/market-quote/instruments/exchange/MCX.json.gz"
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=10) as resp:
        raw = gzip.decompress(resp.read()).decode("utf-8")
    instruments = json.loads(raw)

    now_ms = int(now * 1000)
    futs = [
        x for x in instruments
        if str(x.get("name", "")).upper() == "CRUDEOIL"
        and str(x.get("instrument_type", "")).upper() == "FUT"
        and int(x.get("expiry", 0) or 0) >= now_ms
    ]
    futs.sort(key=lambda x: int(x.get("expiry", 0)))
    if not futs:
        raise RuntimeError("No active MCX CRUDEOIL FUT found")

    front = futs[0]
    key = str(front["instrument_key"])
    tsym = str(front.get("trading_symbol", "CRUDEOIL FUT"))
    _MCX_CRUDE_CACHE.update({"ts": now, "key": key, "symbol": tsym})
    return key, tsym


def _fetch_mcx_crude_upstox() -> Dict[str, Any]:
    token = _get_upstox_token_for_snapshot()
    if not token:
        raise RuntimeError("No Upstox token found")

    key, tsym = _resolve_active_mcx_crude_key()
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/json",
        "User-Agent": "Mozilla/5.0",
    }

    # 1. Full market quote for live LTP & net/percent change vs previous close
    q_url = f"https://api.upstox.com/v2/market-quote/quotes?instrument_key={urllib.parse.quote(key)}"
    req = urllib.request.Request(q_url, headers=headers)
    with urllib.request.urlopen(req, timeout=8) as resp:
        q_json = json.loads(resp.read().decode("utf-8"))

    q_map = q_json.get("data") or {}
    q_obj = next(iter(q_map.values()), {}) if isinstance(q_map, dict) else {}
    ltp = float(q_obj.get("last_price") or 0.0)
    ohlc = q_obj.get("ohlc") or {}
    prev_close = float(ohlc.get("close") or q_obj.get("cp") or 0.0)
    if ltp <= 0:
        raise RuntimeError("Invalid MCX LTP")

    if prev_close > 0:
        change_pct = ((ltp - prev_close) / prev_close) * 100.0
    else:
        net_chg = float(q_obj.get("net_change") or 0.0)
        base = ltp - net_chg
        change_pct = (net_chg / base) * 100.0 if base > 0 else 0.0

    # 2. Intraday 5-minute candles for sparkline
    norm = [50.0] * 12
    try:
        c_url = f"https://api.upstox.com/v2/historical-candle/intraday/{urllib.parse.quote(key)}/5minute"
        creq = urllib.request.Request(c_url, headers=headers)
        with urllib.request.urlopen(creq, timeout=8) as cresp:
            c_json = json.loads(cresp.read().decode("utf-8"))
        candles = ((c_json.get("data") or {}).get("candles") or [])
        closes = [float(c[4]) for c in reversed(candles) if len(c) >= 5]
        if len(closes) >= 2:
            tail = closes[-18:]
            lo, hi = min(tail), max(tail)
            norm = [50.0 for _ in tail] if math.isclose(hi, lo) else [
                round(15.0 + ((v - lo) / (hi - lo)) * 70.0, 1) for v in tail
            ]
    except Exception:
        pass

    return {
        "ok": True,
        "price": round(ltp, 2),
        "changePct": round(change_pct, 2),
        "series": norm,
        "source": f"UPSTOX_MCX ({tsym})",
    }


def fetch_series_and_change(yf_ticker: str, invert: bool = False) -> Dict[str, Any]:
    try:
        import yfinance as yf
        tkr = yf.Ticker(yf_ticker)
        # Use daily bars for true 1-day session % change vs previous close
        d_hist = tkr.history(period="5d", interval="1d")
        d_closes = [float(x) for x in d_hist["Close"].dropna().tolist()] if not d_hist.empty else []

        h_hist = tkr.history(period="2d", interval="15m")
        h_closes = [float(x) for x in h_hist["Close"].dropna().tolist()] if not h_hist.empty else d_closes

        if len(d_closes) >= 1:
            latest = h_closes[-1] if h_closes else d_closes[-1]
            last_d_date = d_hist.index[-1].date() if not d_hist.empty else None
            last_h_date = h_hist.index[-1].date() if not h_hist.empty else last_d_date
            if len(d_closes) >= 2 and (last_d_date == last_h_date or abs(latest - d_closes[-1]) < 1e-6):
                prev_close = d_closes[-2]
            else:
                prev_close = d_closes[-1]
            change_pct = ((latest - prev_close) / prev_close) * 100.0 if prev_close else 0.0
            if invert:
                change_pct = -change_pct

            tail = (h_closes or d_closes)[-18:]
            lo, hi = min(tail), max(tail)
            if math.isclose(hi, lo):
                norm = [50.0 for _ in tail]
            else:
                norm = [round(15.0 + ((v - lo) / (hi - lo)) * 70.0, 1) for v in tail]

            return {
                "ok": True,
                "price": round(latest, 2),
                "changePct": round(change_pct, 2),
                "series": norm,
                "source": "YFINANCE_LIVE",
            }
    except Exception:
        pass

    return {
        "ok": False,
        "price": 0.0,
        "changePct": 0.0,
        "series": [50.0] * 12,
        "source": "UNAVAILABLE",
    }



# === UPSTOX PRIMARY SOURCE (INDICES + MCX COMMODITIES) ===
_UPSTOX_INDEX_MAP = {
    "NIFTY": "NSE_INDEX|Nifty 50",
    "NIFTY 50": "NSE_INDEX|Nifty 50",
    "^NSEI": "NSE_INDEX|Nifty 50",
    "BANKNIFTY": "NSE_INDEX|Nifty Bank",
    "BANK NIFTY": "NSE_INDEX|Nifty Bank",
    "^NSEBANK": "NSE_INDEX|Nifty Bank",
    "SENSEX": "BSE_INDEX|SENSEX",
    "^BSESN": "BSE_INDEX|SENSEX",
}

_UPSTOX_MCX_CACHE = {"ts": 0.0, "keys": {}}

def _resolve_mcx_keys(tok: str):
    import datetime as _dt, gzip as _gz, json as _json, time as _t, urllib.request as _ur
    now = _t.time()
    if _UPSTOX_MCX_CACHE["keys"] and (now - _UPSTOX_MCX_CACHE["ts"]) < 21600:
        return _UPSTOX_MCX_CACHE["keys"]
    found = {}
    try:
        raw = _ur.urlopen("https://assets.upstox.com/market-quote/instruments/exchange/MCX.json.gz", timeout=12).read()
        items = _json.loads(_gz.decompress(raw))
        today_ms = int(_dt.datetime.now().timestamp() * 1000)
        for sym in ("GOLD", "SILVER", "CRUDEOIL"):
            futs = [
                x for x in items
                if x.get("instrument_type") == "FUT"
                and (x.get("expiry") or 0) >= today_ms
                and (
                    str(x.get("name", "")).upper().replace(" ", "") == sym
                    or str(x.get("trading_symbol", "")).upper().startswith(sym)
                )
            ]
            futs.sort(key=lambda x: x.get("expiry") or 0)
            if futs and futs[0].get("instrument_key"):
                found[sym] = futs[0]["instrument_key"]
    except Exception:
        pass
    if found:
        _UPSTOX_MCX_CACHE["ts"] = now
        _UPSTOX_MCX_CACHE["keys"] = found
    return found

def _india_market_status():
    import datetime as _dt
    try:
        from zoneinfo import ZoneInfo
        now = _dt.datetime.now(ZoneInfo("Asia/Kolkata"))
    except Exception:
        now = _dt.datetime.utcnow() + _dt.timedelta(hours=5, minutes=30)
    if now.weekday() >= 5:
        return "CLOSED", now.strftime("%Y-%m-%d %H:%M:%S IST")
    mins = now.hour * 60 + now.minute
    if 9 * 60 <= mins < 9 * 60 + 15:
        return "PRE_OPEN", now.strftime("%Y-%m-%d %H:%M:%S IST")
    if 9 * 60 + 15 <= mins <= 15 * 60 + 30:
        return "LIVE", now.strftime("%Y-%m-%d %H:%M:%S IST")
    return "CLOSED", now.strftime("%Y-%m-%d %H:%M:%S IST")

def _fetch_upstox_index_quotes():
    import json as _json, subprocess as _sp
    tok = os.getenv("UPSTOX_ACCESS_TOKEN", "").strip()
    if not tok:
        return {}
    keys = ["NSE_INDEX|Nifty 50", "NSE_INDEX|Nifty Bank", "BSE_INDEX|SENSEX"]
    mcx_map = _resolve_mcx_keys(tok)
    for k in mcx_map.values():
        keys.append(k)
    url = "https://api.upstox.com/v2/market-quote/quotes?instrument_key=" + ",".join(k.replace(" ", "%20") for k in keys)
    try:
        raw = _sp.check_output(
            [
                "curl", "-sS", "--max-time", "8",
                "-H", "Accept: application/json",
                "-H", f"Authorization: Bearer {tok}",
                url,
            ],
            text=True,
            stderr=_sp.DEVNULL,
        )
        data = _json.loads(raw).get("data") or {}
    except Exception:
        return {}
    out = {}
    for _, v in data.items():
        if not isinstance(v, dict):
            continue
        ikey = v.get("instrument_token") or v.get("symbol") or ""
        ohlc = v.get("ohlc") or {}
        last = float(v.get("last_price") or ohlc.get("close") or 0)
        prev = float(ohlc.get("close") or last or 0)
        net = float(v.get("net_change") or (last - prev if prev else 0))
        pct = round((net / prev) * 100.0, 2) if prev else 0.0
        ts = v.get("last_trade_time") or v.get("timestamp") or ""
        rec = {"price": round(last, 2), "changePct": pct, "timestamp": str(ts)}
        out[ikey] = rec
        out[ikey.replace(":", "|")] = rec
    # Also attach direct symbol aliases for MCX commodities
    for sym, ikey in mcx_map.items():
        if ikey in out:
            out[sym] = out[ikey]
    return out


@app.get("/api/market-snapshot")
def get_market_snapshot(force: int = 0) -> Dict[str, Any]:
    now_ts = time.time()
    if not force and _SNAPSHOT_CACHE["payload"] is not None and (now_ts - _SNAPSHOT_CACHE["ts"]) < 15.0:
        return _SNAPSHOT_CACHE["payload"]
    _mkt_status, _ist_now = _india_market_status()
    _up_quotes = _fetch_upstox_index_quotes()

    from datetime import datetime as _DatetimeClass
    now_ist = _DatetimeClass.now(IST)
    results = []

    from concurrent.futures import ThreadPoolExecutor

    def _fetch_one(item: Dict[str, Any]) -> Dict[str, Any]:
        sym = item["symbol"]
        is_risk = sym == "GLOBALRISK"
        if sym == "CRUDEOIL":
            try:
                res = _fetch_mcx_crude_upstox()
                if res.get("ok"):
                    return res
            except Exception:
                pass
            return fetch_series_and_change(item["yf"], invert=False)
        return fetch_series_and_change(item["yf"], invert=is_risk)

    with ThreadPoolExecutor(max_workers=2) as pool:
        fetched_list = list(pool.map(_fetch_one, SYMBOL_MAP))

    for item, data in zip(SYMBOL_MAP, fetched_list):
        sym = item["symbol"]

        # Score from -10.0 to +10.0 based on 1-day session % move (3.0% move = +/-9.6)
        raw_score = clamp(data["changePct"] * 3.2, -10.0, 10.0)
        score = round(raw_score, 1)
        regime = regime_from_score(score)

        note = item["note"] if data["ok"] else "Feed unavailable right now — check network/ticker"

        results.append({
            "symbol": sym,
            "price": data["price"],
            "changePct": data["changePct"],
            "score": score,
            "regimeLabel": regime,
            "note": note,
            "weightedBadge": None,
            "momentumFactor": round(clamp(data["changePct"] * 2.2, -6.5, 6.5), 2),
            "trendFactor": round(clamp(score * 0.35, -3.5, 3.5), 2),
            "series": data["series"],
            "source": data.get("source", "YFINANCE_LIVE" if data["ok"] else "UNAVAILABLE"),
            "marketStatus": _mkt_status,
            "timestamp": _ist_now,
        })



    payload = {
        "updatedAtIst": now_ist.strftime("%d %b %Y, %I:%M:%S %p IST"),
        "instruments": results,
    }
    _SNAPSHOT_CACHE["ts"] = now_ts
    for _card in payload.get("instruments", []):
        if not isinstance(_card, dict):
            continue
        _cname = str(_card.get("symbol") or _card.get("name") or "").upper()
        _ckey = _UPSTOX_INDEX_MAP.get(_cname) or (_cname if _cname in _up_quotes else None)
        if _ckey and _ckey in _up_quotes:
            _q = _up_quotes[_ckey]
            if _q["price"] > 0:
                _card["price"] = _q["price"]
                _card["changePct"] = _q["changePct"]
                _card["source"] = "UPSTOX_LIVE" if _mkt_status == "LIVE" else "UPSTOX_CLOSE"
                _card["marketStatus"] = _mkt_status
                if _q.get("timestamp"):
                    _card["timestamp"] = _q["timestamp"]
    _SNAPSHOT_CACHE["payload"] = payload
    return payload

import os
import httpx
from fastapi import HTTPException

UPSTOX_INDEX_KEYS = {
    "NIFTY": "NSE_INDEX|Nifty 50",
    "BANKNIFTY": "NSE_INDEX|Nifty Bank",
    "SENSEX": "BSE_INDEX|SENSEX",
}


INDEX_CONFIG = {
    "NIFTY": {"instrument_key": "NSE_INDEX|Nifty 50", "step": 50.0, "cadence": "weekly"},
    "BANKNIFTY": {"instrument_key": "NSE_INDEX|Nifty Bank", "step": 100.0, "cadence": "monthly"},
    "SENSEX": {"instrument_key": "BSE_INDEX|SENSEX", "step": 100.0, "cadence": "weekly"},
}


def _classify_expiries(expiries: list[str], cadence: str) -> list[dict]:
    sorted_exp = sorted({e for e in expiries if e})
    if not sorted_exp:
        return []

    if cadence == "monthly":
        # Group expiries by YYYY-MM and take the last expiry of each month (monthly contract)
        by_ym: dict[str, str] = {}
        for d in sorted_exp:
            ym = d[:7]
            by_ym[ym] = d
        monthly_dates = [by_ym[ym] for ym in sorted(by_ym.keys())]
        labels = ["Current Month", "Next Month", "Far Month"]
        items = []
        for idx, d in enumerate(monthly_dates[:6]):
            tag = labels[idx] if idx < len(labels) else f"Month +{idx}"
            items.append({"date": d, "label": f"{tag} ({d})", "tag": tag})
        return items

    weekly_labels = ["Current Week", "Next Week", "Week +2", "Week +3"]
    items = []
    for idx, d in enumerate(sorted_exp[:8]):
        tag = weekly_labels[idx] if idx < len(weekly_labels) else f"Expiry +{idx}"
        items.append({"date": d, "label": f"{tag} ({d})", "tag": tag})
    return items


@app.get("/api/expiries")
async def get_expiries(index: str = "NIFTY"):
    token = os.environ.get("UPSTOX_ACCESS_TOKEN", "").strip()
    if not token:
        raise HTTPException(status_code=401, detail="UPSTOX_ACCESS_TOKEN not set in backend environment")

    idx_key = index.upper().strip()
    cfg = INDEX_CONFIG.get(idx_key)
    if not cfg:
        raise HTTPException(status_code=400, detail=f"Unsupported index: {index}")

    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/json",
    }
    params = {"instrument_key": cfg["instrument_key"]}

    async with httpx.AsyncClient(timeout=12) as client:
        resp = await client.get("https://api.upstox.com/v2/option/contract", params=params, headers=headers)
        if resp.status_code != 200:
            raise HTTPException(status_code=resp.status_code, detail=resp.text[:400])
        payload = resp.json()

    raw = payload.get("data", [])
    raw_dates = [row.get("expiry") for row in raw if row.get("expiry")]
    options = _classify_expiries(raw_dates, cfg["cadence"])
    return {
        "index": idx_key,
        "cadence": cfg["cadence"],
        "expiries": options,
        "defaultExpiry": options[0]["date"] if options else "",
    }



def _classify_buildup(price_chg: float, oi_chg: float) -> dict:
    if price_chg > 1e-6 and oi_chg > 0:
        return {"code": "LB", "label": "Long Buildup", "tone": "bull"}
    if price_chg < -1e-6 and oi_chg > 0:
        return {"code": "SB", "label": "Short Buildup", "tone": "bear"}
    if price_chg > 1e-6 and oi_chg < 0:
        return {"code": "SC", "label": "Short Covering", "tone": "cover"}
    if price_chg < -1e-6 and oi_chg < 0:
        return {"code": "LU", "label": "Long Unwinding", "tone": "unwind"}
    return {"code": "NE", "label": "Neutral", "tone": "flat"}

def _leg_buildup(leg: dict) -> dict:
    if not isinstance(leg, dict):
        return {"code": "NE", "label": "Neutral", "tone": "flat", "price_chg": 0.0, "oi_chg": 0.0}
    mkt = leg.get("market_data") if isinstance(leg.get("market_data"), dict) else leg
    ltp = float(mkt.get("ltp") or mkt.get("last_price") or 0.0)
    prev_close = float(mkt.get("close_price") or mkt.get("prev_close") or mkt.get("cp") or ltp)
    p_chg = float(mkt.get("net_change") if mkt.get("net_change") is not None else (ltp - prev_close))
    oi = float(mkt.get("oi") or mkt.get("open_interest") or 0.0)
    prev_oi = float(mkt.get("prev_oi") or mkt.get("previous_open_interest") or oi)
    o_chg = float(mkt.get("oi_day_change") if mkt.get("oi_day_change") is not None else (oi - prev_oi))
    info = _classify_buildup(p_chg, o_chg)
    info["price_chg"] = round(p_chg, 2)
    info["oi_chg"] = round(o_chg, 0)
    return info

@app.get("/api/option-chain")
async def get_option_chain(
    index: str = "NIFTY",
    expiry: str = "",
    option_type: str = "CE",
):
    token = os.environ.get("UPSTOX_ACCESS_TOKEN", "").strip()
    if not token:
        raise HTTPException(status_code=401, detail="UPSTOX_ACCESS_TOKEN not set in backend environment")

    idx_key = index.upper().strip()
    cfg = INDEX_CONFIG.get(idx_key)
    if not cfg:
        raise HTTPException(status_code=400, detail=f"Unsupported index: {index}")

    instrument_key = cfg["instrument_key"]
    step = cfg["step"]

    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/json",
    }

    async with httpx.AsyncClient(timeout=12) as client:
        selected_expiry = expiry.strip()
        if not selected_expiry:
            c_resp = await client.get(
                "https://api.upstox.com/v2/option/contract",
                params={"instrument_key": instrument_key},
                headers=headers,
            )
            if c_resp.status_code != 200:
                raise HTTPException(status_code=c_resp.status_code, detail=c_resp.text[:400])
            c_data = c_resp.json().get("data", [])
            exp_list = sorted({r.get("expiry") for r in c_data if r.get("expiry")})
            if exp_list:
                selected_expiry = exp_list[0]

        params = {"instrument_key": instrument_key}
        if selected_expiry:
            params["expiry_date"] = selected_expiry

        resp = await client.get("https://api.upstox.com/v2/option/chain", params=params, headers=headers)
        if resp.status_code != 200:
            raise HTTPException(status_code=resp.status_code, detail=resp.text[:400])
        payload = resp.json()

    raw = payload.get("data", [])
    if not raw:
        return {
            "index": idx_key,
            "expiry": selected_expiry,
            "optionType": option_type.upper(),
            "spot": None,
            "rows": [],
            "strikes": [],
        }

    spot = None
    by_strike = {}

    for item in raw:
        strike_val = item.get("strike_price")
        if strike_val is None:
            continue
        strike = float(strike_val)

        if spot is None:
            underlying_spot = (
                item.get("underlying_spot_price")
                or (item.get("market_data") or {}).get("ltp")
            )
            if underlying_spot is not None:
                spot = float(underlying_spot)

        for leg_key, side in [("put_options", "PE"), ("call_options", "CE")]:
            leg = item.get(leg_key)
            if not isinstance(leg, dict):
                continue
            md = leg.get("market_data") or {}
            ltp_raw = md.get("ltp")
            oi_val = float(md.get("oi") or 0.0)
            prev_oi_val = float(md.get("prev_oi") or 0.0)
            oi_chg_val = oi_val - prev_oi_val
            ltp = float(ltp_raw) if ltp_raw is not None else None

            if spot is not None and ltp is not None:
                if side == "CE":
                    intrinsic = round(max(0.0, spot - strike), 2)
                else:
                    intrinsic = round(max(0.0, strike - spot), 2)
                tv = round(max(0.0, ltp - intrinsic), 2)
            else:
                intrinsic = None
                tv = None

            by_strike.setdefault(strike, {})[side] = {
                "ltp": round(ltp, 2) if ltp is not None else None,
                "intrinsic": intrinsic,
                "tv": tv,
                "instrument_key": leg.get("instrument_key") or "",
                "oi": oi_val,
                "prev_oi": prev_oi_val,
                "oi_change": oi_chg_val,
            }

    if spot is None and by_strike:
        spot = sorted(by_strike.keys())[len(by_strike) // 2]

    atm_strike = round(spot / step) * step if spot is not None else 0.0
    all_strikes = sorted(by_strike.keys())

    if atm_strike in all_strikes:
        atm_idx = all_strikes.index(atm_strike)
    else:
        atm_idx = min(range(len(all_strikes)), key=lambda i: abs(all_strikes[i] - atm_strike)) if all_strikes else 0

    start = max(0, atm_idx - 10)
    end = min(len(all_strikes), atm_idx + 11)
    selected_strikes = all_strikes[start:end]

    rows = []
    for k in selected_strikes:
        pe = by_strike.get(k, {}).get("PE", {"ltp": None, "intrinsic": None, "tv": None})
        ce = by_strike.get(k, {}).get("CE", {"ltp": None, "intrinsic": None, "tv": None})
        is_atm = abs(k - atm_strike) < (step / 2.0)

        # Put: ITM when strike > spot, OTM when strike < spot
        if is_atm:
            pe_state = "ATM"
        elif spot is not None and k > spot:
            pe_state = "ITM"
        else:
            pe_state = "OTM"

        # Call: ITM when strike < spot, OTM when strike > spot
        if is_atm:
            ce_state = "ATM"
        elif spot is not None and k < spot:
            ce_state = "ITM"
        else:
            ce_state = "OTM"

        rows.append({
            "strike": k,
            "is_atm": is_atm,
            "pe": {**pe, "state": pe_state},
            "ce": {**ce, "state": ce_state},
        })

    return {
        "index": idx_key,
        "expiry": selected_expiry,
        "optionType": option_type.upper(),
        "spot": round(spot, 2) if spot is not None else None,
        "atmStrike": atm_strike,
        "rows": rows,
        "strikes": rows,
    }




# === FNO TOP 10 MOVERS ===
import gzip,json,os,subprocess,time,urllib.parse,urllib.request
_FNO_EQS={"ts":0.0,"items":[]}; _FNO_Q={"ts":0.0,"data":None}
def _fno_equities():
    now=time.time()
    if _FNO_EQS["items"] and now-_FNO_EQS["ts"]<21600: return _FNO_EQS["items"]
    req=urllib.request.Request("https://assets.upstox.com/market-quote/instruments/exchange/NSE.json.gz",headers={"User-Agent":"Mozilla/5.0","Accept-Encoding":"gzip"})
    with urllib.request.urlopen(req,timeout=25) as r: raw=r.read()
    try: raw=gzip.decompress(raw)
    except Exception: pass
    rows=json.loads(raw.decode("utf-8"))
    fo_syms,eq_map=set(),{}
    for x in rows:
        seg=x.get("segment")
        if seg=="NSE_FO" and (x.get("underlying_type") or "").upper()=="EQUITY":
            s=(x.get("underlying_symbol") or "").strip().upper()
            if s: fo_syms.add(s)
        elif seg=="NSE_EQ" and (x.get("instrument_type") or "").upper()=="EQ":
            s=(x.get("trading_symbol") or "").strip().upper(); k=x.get("instrument_key")
            if s and k and s not in eq_map: eq_map[s]={"symbol":s,"instrument_key":k}
    out=[eq_map[s] for s in sorted(fo_syms) if s in eq_map]
    if out: _FNO_EQS["ts"],_FNO_EQS["items"]=now,out
    return out
def _fetch_upstox_batch(keys,tok):
    qs=urllib.parse.urlencode({"instrument_key":",".join(keys)})
    url=f"https://api.upstox.com/v2/market-quote/quotes?{qs}"
    try:
        raw=subprocess.check_output(["curl","-sS","--max-time","15","-H","Accept: application/json","-H",f"Authorization: Bearer {tok}",url],text=True,stderr=subprocess.STDOUT)
        return json.loads(raw),""
    except subprocess.CalledProcessError as ce:
        return None,f"curl failed: {ce.output.strip()[:180]}"
    except Exception as ex:
        return None,str(ex)
    if isinstance(_oc_payload, dict):
        _rows = _oc_payload.get("rows") or _oc_payload.get("chain") or _oc_payload.get("data") or []
        _summary = {"LB": 0, "SB": 0, "SC": 0, "LU": 0, "NE": 0}
        if isinstance(_rows, list):
            for _r in _rows:
                if not isinstance(_r, dict):
                    continue
                ce_b = _leg_buildup(_r.get("ce") or _r.get("call_options") or _r.get("CE") or {})
                pe_b = _leg_buildup(_r.get("pe") or _r.get("put_options") or _r.get("PE") or {})
                _r["ce_buildup"] = ce_b
                _r["pe_buildup"] = pe_b
                _summary[ce_b["code"]] = _summary.get(ce_b["code"], 0) + 1
                _summary[pe_b["code"]] = _summary.get(pe_b["code"], 0) + 1
        _oc_payload["buildup_summary"] = _summary
    return _oc_payload

@app.get("/api/fno-movers")
def api_fno_movers(refresh:int=0):
    tok=os.getenv("UPSTOX_ACCESS_TOKEN","").strip()
    if not tok: return {"status":"error","detail":"UPSTOX_ACCESS_TOKEN not set in server process env.","count":0,"bullish":[],"bearish":[]}
    now=time.time()
    if not refresh and _FNO_Q["data"] and now-_FNO_Q["ts"]<20: return _FNO_Q["data"]
    try: eqs=_fno_equities()
    except Exception as e: return {"status":"error","detail":f"Instrument fetch failed: {e}","count":0,"bullish":[],"bearish":[]}
    kmap={x["instrument_key"]:x["symbol"] for x in eqs}; keys=list(kmap.keys()); quotes={}; last_err=""
    for i in range(0,len(keys),50):
        parsed,err=_fetch_upstox_batch(keys[i:i+50],tok)
        if err:
            last_err=err
            if "401" in err or "403" in err: break
            continue
        if isinstance(parsed,dict) and parsed.get("status")=="error":
            last_err=str(parsed.get("message") or parsed.get("detail") or parsed)
            continue
        for _,q in ((parsed or {}).get("data") or {}).items():
            sym=kmap.get(q.get("instrument_token") or "") or (q.get("symbol") or "").split(":")[-1].replace("-EQ","").upper()
            ltp=float(q.get("last_price") or 0.0); o=q.get("ohlc") or {}
            raw_chg=q.get("net_change")
            if raw_chg is not None and raw_chg != "":
                chg=float(raw_chg)
                prev=ltp - chg
            else:
                prev=float(o.get("close") or q.get("prev_close") or q.get("close") or 0.0)
                chg=ltp - prev if prev > 0 else 0.0
            if sym and ltp>0 and prev>0:
                quotes[sym]={"symbol":sym,"ltp":round(ltp,2),"change":round(chg,2),"pct_change":round((chg/prev)*100.0,2),"low":round(float(o.get("low") or 0.0),2),"high":round(float(o.get("high") or 0.0),2),"volume":int(q.get("volume") or 0)}
    vals=list(quotes.values())
    if not vals and last_err: return {"status":"error","detail":last_err,"count":0,"bullish":[],"bearish":[]}
    res={"status":"ok","updated_at":time.strftime("%H:%M:%S"),"count":len(vals),"bullish":sorted(vals,key=lambda x:x["pct_change"],reverse=True)[:10],"bearish":sorted(vals,key=lambda x:x["pct_change"])[:10]}
    if vals: _FNO_Q["ts"],_FNO_Q["data"]=now,res
    return res
# === END FNO TOP 10 MOVERS ===

# === FNO CANDLES API ===
import datetime as _dt_mod

def _interp(val: float, v_lo: float, v_hi: float, r_lo: float, r_hi: float) -> float:
    if v_hi == v_lo:
        return round((r_lo + r_hi) / 2.0, 2)
    pct = (val - v_lo) / (v_hi - v_lo)
    return round(r_lo + pct * (r_hi - r_lo), 2)


def _ema_series(vals: list[float], length: int) -> list[float]:
    if not vals or length < 1:
        return []
    k = 2.0 / (length + 1.0)
    out = [vals[0]]
    for x in vals[1:]:
        out.append(x * k + out[-1] * (1.0 - k))
    return out


def _sma_series(vals: list[float], length: int) -> list[float]:
    if not vals or length < 1:
        return []
    out = []
    for i in range(len(vals)):
        w = vals[max(0, i - length + 1):i + 1]
        out.append(sum(w) / len(w))
    return out


def _rsi_score(closes: list[float], length: int = 14) -> float | None:
    if len(closes) <= length:
        return None
    gains, losses = [], []
    for i in range(1, len(closes)):
        diff = closes[i] - closes[i - 1]
        gains.append(max(diff, 0.0))
        losses.append(max(-diff, 0.0))
    avg_g = sum(gains[-length:]) / length
    avg_l = sum(losses[-length:]) / length
    if avg_l == 0:
        rsi = 100.0 if avg_g > 0 else 50.0
    else:
        rs = avg_g / avg_l
        rsi = 100.0 - (100.0 / (1.0 + rs))
    if rsi > 70:
        return _interp(rsi, 70, 100, 75, 100)
    if rsi > 50:
        return _interp(rsi, 50, 70, 50, 75)
    if rsi > 30:
        return _interp(rsi, 30, 50, 25, 50)
    return _interp(rsi, 0, 30, 0, 25)


def _stoch_score(highs: list[float], lows: list[float], closes: list[float], k_len: int = 14, smooth: int = 3) -> float | None:
    if len(closes) < k_len + smooth:
        return None
    raw_k = []
    for i in range(len(closes)):
        hh = max(highs[max(0, i - k_len + 1):i + 1])
        ll = min(lows[max(0, i - k_len + 1):i + 1])
        raw_k.append(50.0 if hh == ll else ((closes[i] - ll) / (hh - ll)) * 100.0)
    k_val = _sma_series(raw_k, smooth)[-1]
    if k_val > 80:
        return _interp(k_val, 80, 100, 75, 100)
    if k_val > 50:
        return _interp(k_val, 50, 80, 50, 75)
    if k_val > 20:
        return _interp(k_val, 20, 50, 25, 50)
    return _interp(k_val, 0, 20, 0, 25)


def _cci_score(highs: list[float], lows: list[float], closes: list[float], length: int = 20) -> float | None:
    if len(closes) < length:
        return None
    tp = [(highs[i] + lows[i] + closes[i]) / 3.0 for i in range(len(closes))]
    win = tp[-length:]
    mean_tp = sum(win) / length
    mad = sum(abs(x - mean_tp) for x in win) / length
    cci = 0.0 if mad == 0 else (tp[-1] - mean_tp) / (0.015 * mad)
    if cci > 100:
        return 100.0 if cci > 300 else _interp(cci, 100, 300, 75, 100)
    if cci >= 0:
        return _interp(cci, 0, 100, 50, 75)
    if cci < -100:
        return 0.0 if cci < -300 else _interp(cci, -300, -100, 0, 25)
    return _interp(cci, -100, 0, 25, 50)


def _bbp_score(highs: list[float], lows: list[float], closes: list[float], length: int = 13) -> float | None:
    if len(closes) < length + 5:
        return None
    ema_c = _ema_series(closes, length)
    bbp = [highs[i] + lows[i] - 2.0 * ema_c[i] for i in range(len(closes))]
    win = bbp[-min(len(bbp), 100):]
    mean_v = sum(win) / len(win)
    var_v = sum((x - mean_v) ** 2 for x in win) / len(win)
    sd = var_v ** 0.5
    upper = mean_v + 2.0 * sd
    lower = mean_v - 2.0 * sd
    last_v = bbp[-1]
    if last_v > upper and upper > 0:
        return 100.0 if last_v > 1.5 * upper else _interp(last_v, upper, 1.5 * upper, 75, 100)
    if last_v > 0 and upper != 0:
        return _interp(last_v, 0, upper, 50, 75)
    if last_v < lower and lower < 0:
        return 0.0 if last_v < 1.5 * lower else _interp(last_v, 1.5 * lower, lower, 0, 25)
    if last_v < 0 and lower != 0:
        return _interp(last_v, lower, 0, 25, 50)
    return 50.0


def _ma_score(closes: list[float], length: int = 20) -> float | None:
    if len(closes) < length:
        return None
    sma = _sma_series(closes, length)[-1]
    if sma == 0:
        return None
    pct_diff = ((closes[-1] - sma) / sma) * 100.0
    return round(max(0.0, min(100.0, 50.0 + pct_diff * 12.5)), 2)


def _bb_score(closes: list[float], length: int = 20, mult: float = 2.0) -> float | None:
    if len(closes) < length:
        return None
    win = closes[-length:]
    basis = sum(win) / length
    sd = (sum((x - basis) ** 2 for x in win) / length) ** 0.5
    band = mult * sd
    if band == 0:
        return 50.0
    z = (closes[-1] - basis) / band
    return round(max(0.0, min(100.0, 50.0 + z * 25.0)), 2)


def _linreg_score(closes: list[float], length: int = 25) -> float | None:
    if len(closes) < length:
        return None
    y = closes[-length:]
    x = list(range(length))
    mx = sum(x) / length
    my = sum(y) / length
    num = sum((x[i] - mx) * (y[i] - my) for i in range(length))
    den_x = sum((x[i] - mx) ** 2 for i in range(length)) ** 0.5
    den_y = sum((y[i] - my) ** 2 for i in range(length)) ** 0.5
    if den_x == 0 or den_y == 0:
        return 50.0
    corr = num / (den_x * den_y)
    return round(max(0.0, min(100.0, 50.0 * corr + 50.0)), 2)


def _ms_score(highs: list[float], lows: list[float], closes: list[float], length: int = 5) -> float | None:
    if len(closes) < length * 2 + 1:
        return None
    ph = max(highs[-(length * 2 + 1):-1])
    pl = min(lows[-(length * 2 + 1):-1])
    c = closes[-1]
    if c > ph:
        return 75.0
    if c < pl:
        return 25.0
    if ph == pl:
        return 50.0
    return round(max(0.0, min(100.0, ((c - pl) / (ph - pl)) * 100.0)), 2)


def _compute_sentiment_breakdown(candles: list[dict]) -> dict | None:
    if not isinstance(candles, list) or len(candles) < 15:
        return None
    highs = [float(c["high"]) for c in candles if c.get("high") is not None]
    lows = [float(c["low"]) for c in candles if c.get("low") is not None]
    closes = [float(c["close"]) for c in candles if c.get("close") is not None]
    if min(len(highs), len(lows), len(closes)) < 15:
        return None

    parts = {
        "RSI": _rsi_score(closes, 14),
        "STOCH": _stoch_score(highs, lows, closes, 14, 3),
        "CCI": _cci_score(highs, lows, closes, 20),
        "BBP": _bbp_score(highs, lows, closes, 13),
        "MA20": _ma_score(closes, 20),
        "BB": _bb_score(closes, 20, 2.0),
        "REG": _linreg_score(closes, 25),
        "MS": _ms_score(highs, lows, closes, 5),
    }
    valid_vals = [v for v in parts.values() if isinstance(v, (int, float))]
    if not valid_vals:
        return None

    score = round(sum(valid_vals) / len(valid_vals), 1)
    if score >= 80:
        label = "STRONG BULLISH"
    elif score > 60:
        label = "BULLISH"
    elif score >= 40:
        label = "NEUTRAL"
    elif score > 20:
        label = "BEARISH"
    else:
        label = "STRONG BEARISH"

    return {
        "score": score,
        "label": label,
        "components": parts,
    }


@app.get("/api/candles")
def api_candles(symbol: str, interval: str = "15minute"):
    tok = os.getenv("UPSTOX_ACCESS_TOKEN", "").strip()
    raw_sym = symbol.strip().upper().replace("-EQ", "")
    YF_CANDLE_MAP = {
        "CRUDEOIL": "CL=F",
        "CRUDE OIL": "CL=F",
        "WTI": "CL=F",
        "GOLD": "GC=F",
        "GOLD FUTURES": "GC=F",
        "SILVER": "SI=F",
        "SILVER FUTURES": "SI=F",
        "BITCOIN": "BTC-USD",
        "BTC": "BTC-USD",
        "NASDAQ": "^IXIC",
        "DJI": "^DJI",
        "DOW": "^DJI",
        "GLOBALRISK": "^INDIAVIX",
    }

    if raw_sym in YF_CANDLE_MAP:
        import math as _cmath
        import yfinance as _cyf

        yf_sym = YF_CANDLE_MAP[raw_sym]
        iv_map = {
            "1minute": ("1m", "5d"),
            "5minute": ("5m", "10d"),
            "15minute": ("15m", "1mo"),
            "30minute": ("30m", "1mo"),
            "60minute": ("60m", "3mo"),
            "1hour": ("60m", "3mo"),
            "day": ("1d", "6mo"),
            "1day": ("1d", "6mo"),
        }
        yf_interval, yf_period = iv_map.get(interval.lower(), ("15m", "1mo"))

        try:
            df = _cyf.Ticker(yf_sym).history(period=yf_period, interval=yf_interval)
        except Exception as exc:
            return {"status": "error", "detail": f"yfinance candle fetch failed for {raw_sym} ({yf_sym}): {exc}"}

        if df is None or df.empty:
            return {"status": "error", "detail": f"No live candle data available for {raw_sym} ({yf_sym})"}

        rows_by_ts = {}
        for ts_idx, row in df.iterrows():
            try:
                o = float(row["Open"])
                h = float(row["High"])
                l = float(row["Low"])
                c = float(row["Close"])
                v_raw = row.get("Volume", 0)
                v = int(float(v_raw)) if v_raw is not None and _cmath.isfinite(float(v_raw)) else 0
            except Exception:
                continue

            if not (
                _cmath.isfinite(o) and _cmath.isfinite(h) and _cmath.isfinite(l) and _cmath.isfinite(c)
                and o > 0 and h > 0 and l > 0 and c > 0
            ):
                continue

            ts_str = ts_idx.isoformat() if hasattr(ts_idx, "isoformat") else str(ts_idx)
            rows_by_ts[ts_str] = {
                "time": ts_str,
                "open": round(o, 2),
                "high": round(h, 2),
                "low": round(l, 2),
                "close": round(c, 2),
                "volume": max(0, v),
            }

        candles = [rows_by_ts[k] for k in sorted(rows_by_ts.keys())]
        if not candles:
            return {"status": "error", "detail": f"No valid OHLC rows returned for {raw_sym} ({yf_sym})"}

        return {
            "status": "ok",
            "symbol": raw_sym,
            "yf_symbol": yf_sym,
            "interval": interval,
            "source": "YFINANCE_LIVE",
            "sentiment": _compute_sentiment_breakdown(candles),
            "candles": candles,
        }

    INDEX_MAP = {
        "NIFTY": "NSE_INDEX|Nifty 50",
        "NIFTY 50": "NSE_INDEX|Nifty 50",
        "NIFTY50": "NSE_INDEX|Nifty 50",
        "BANKNIFTY": "NSE_INDEX|Nifty Bank",
        "BANK NIFTY": "NSE_INDEX|Nifty Bank",
        "NIFTY BANK": "NSE_INDEX|Nifty Bank",
        "FINNIFTY": "NSE_INDEX|Nifty Fin Service",
        "FIN NIFTY": "NSE_INDEX|Nifty Fin Service",
        "NIFTY FIN SERVICE": "NSE_INDEX|Nifty Fin Service",
        "MIDCPNIFTY": "NSE_INDEX|NIFTY MID SELECT",
        "MIDCAP NIFTY": "NSE_INDEX|NIFTY MID SELECT",
        "NIFTY MIDCAP": "NSE_INDEX|NIFTY MID SELECT",
        "SENSEX": "BSE_INDEX|SENSEX",
        "BSE SENSEX": "BSE_INDEX|SENSEX",
        "BANKEX": "BSE_INDEX|BANKEX",
        "INDIA VIX": "NSE_INDEX|India VIX",
        "INDIAVIX": "NSE_INDEX|India VIX",
        "VIX": "NSE_INDEX|India VIX",
    }
    sym = raw_sym
    if "|" in symbol.strip():
        match = {"symbol": symbol.strip(), "instrument_key": symbol.strip()}
    elif sym in INDEX_MAP:
        match = {"symbol": sym, "instrument_key": INDEX_MAP[sym]}
    else:
        eqs = _fno_equities()
        match = next((x for x in eqs if x["symbol"] == sym), None)
    if not match:
        return {"status": "error", "detail": f"Symbol not found: {sym}"}

    ikey = urllib.parse.quote(match["instrument_key"], safe="")
    try:
        import datetime as _dt
        import json as _json
        import subprocess as _sp
        import urllib.parse as _up

        ikey = _up.quote(match["instrument_key"], safe="")
        today = _dt.datetime.now(IST).date()
        candles = []

        if interval in ("1minute", "5minute", "15minute", "30minute"):
            unit = "minutes"
            mins = interval.replace("minute", "")
            from_dt = (today - _dt.timedelta(days=7)).isoformat()
            to_dt = today.isoformat()
            urls = [
                f"https://api.upstox.com/v3/historical-candle/{ikey}/{unit}/{mins}/{to_dt}/{from_dt}",
                f"https://api.upstox.com/v3/historical-candle/intraday/{ikey}/{unit}/{mins}",
            ]
        else:
            from_dt = (today - _dt.timedelta(days=180)).isoformat()
            to_dt = today.isoformat()
            urls = [
                f"https://api.upstox.com/v3/historical-candle/{ikey}/days/1/{to_dt}/{from_dt}"
            ]

        def _fetch_upstox_urls(url_list):
            out = []
            seen_ts = set()
            for u in url_list:
                for attempt in range(2):
                    try:
                        raw = _sp.check_output(
                            [
                                "curl", "-sS", "--max-time", "15",
                                "-H", "Accept: application/json",
                                "-H", f"Authorization: Bearer {tok}",
                                u,
                            ],
                            text=True,
                            stderr=_sp.STDOUT,
                        )
                        parsed = _json.loads(raw)
                        rows = ((parsed.get("data") or {}).get("candles") or [])
                        for row in rows:
                            if not isinstance(row, (list, tuple)) or len(row) < 5:
                                continue
                            ts = row[0]
                            if ts not in seen_ts:
                                seen_ts.add(ts)
                                vol = int(float(row[5])) if len(row) > 5 and row[5] is not None else 0
                                out.append({
                                    "time": ts,
                                    "open": float(row[1]),
                                    "high": float(row[2]),
                                    "low": float(row[3]),
                                    "close": float(row[4]),
                                    "volume": max(0, vol),
                                })
                        if rows:
                            break
                    except Exception:
                        pass
                    if attempt == 0:
                        time.sleep(0.35)
            return out

        _cache_key = f"{sym}|{interval}"
        if "_CANDLE_CACHE" not in globals():
            globals()["_CANDLE_CACHE"] = {}

        candles = _fetch_upstox_urls(urls)

        # Wider lookback fallback (holidays / long weekends / transient empty window)
        if not candles:
            if interval in ("1minute", "5minute", "15minute", "30minute"):
                wide_from = (today - _dt.timedelta(days=21)).isoformat()
                wide_urls = [
                    f"https://api.upstox.com/v3/historical-candle/{ikey}/{unit}/{mins}/{to_dt}/{wide_from}",
                ]
            else:
                wide_from = (today - _dt.timedelta(days=365)).isoformat()
                wide_urls = [
                    f"https://api.upstox.com/v3/historical-candle/{ikey}/days/1/{to_dt}/{wide_from}",
                ]
            candles = _fetch_upstox_urls(wide_urls)

        candles.sort(key=lambda c: str(c["time"]))

        if candles:
            globals()["_CANDLE_CACHE"][_cache_key] = candles
        elif _cache_key in globals()["_CANDLE_CACHE"]:
            candles = globals()["_CANDLE_CACHE"][_cache_key]

        if not candles:
            fb = _yf_index_fallback(sym) if '_yf_index_fallback' in globals() else None
            if fb:
                return fb
            return {"status": "error", "detail": f"NOT AVAILABLE — No live candle bars returned for {sym}"}

        return {
            "status": "ok",
            "symbol": sym,
            "interval": interval,
            "source": "UPSTOX_LIVE",
            "sentiment": _compute_sentiment_breakdown(candles),
            "candles": candles,
        }
    except Exception as exc:
        return {"status": "error", "detail": f"NOT AVAILABLE — {exc}"}

@app.get("/api/fno-symbols")
def api_fno_symbols():
    try:
        eqs = _fno_equities()
        syms = sorted({str(x.get("symbol", "")).strip().upper() for x in eqs if x.get("symbol")})
        return {"status": "ok", "count": len(syms), "symbols": syms}
    except Exception as exc:
        return {"status": "error", "detail": str(exc), "symbols": []}
# === END FNO SYMBOLS API ===

@app.get("/static/lightweight-charts.js")
def serve_lwc():
    from fastapi.responses import FileResponse
    return FileResponse(BASE_DIR / "static" / "lightweight-charts.js", media_type="application/javascript")

# === FNO SYMBOLS API ===



# === FNO DAILY CONSOLIDATION SCANNER (PRO) ===
_CONSOL_CACHE = {}

def _fetch_daily_candles_upstox(ikey: str, tok: str, days_back: int = 90):
    import datetime as _dt, json as _json, subprocess as _sp, urllib.parse as _up
    to_d = _dt.date.today().isoformat()
    from_d = (_dt.date.today() - _dt.timedelta(days=days_back)).isoformat()
    enc_k = _up.quote(ikey, safe="")
    url = f"https://api.upstox.com/v2/historical-candle/{enc_k}/day/{to_d}/{from_d}"
    headers = ["-H", "Accept: application/json"]
    if tok:
        headers += ["-H", f"Authorization: Bearer {tok}"]
    raw = _sp.check_output(
        ["curl", "-sS", "--max-time", "10"] + headers + [url],
        text=True,
        stderr=_sp.DEVNULL,
    )
    data = _json.loads(raw)
    bars = (data.get("data") or {}).get("candles") or []
    out = []
    for b in reversed(bars):
        if len(b) >= 5:
            out.append({
                "time": b[0],
                "open": float(b[1]),
                "high": float(b[2]),
                "low": float(b[3]),
                "close": float(b[4]),
                "volume": int(b[5]) if len(b) > 5 else 0,
            })
    return out

def _score_consolidation(sym: str, bars: list, lookback: int = 15, max_range_pct: float = 8.0):
    if len(bars) < max(lookback + 5, 25):
        return None
    win = bars[-(lookback + 1):-1] if len(bars) > lookback + 1 else bars[-lookback:]
    today = bars[-1]
    highs = [b["high"] for b in win]
    lows = [b["low"] for b in win]
    closes = [b["close"] for b in bars]
    vols = [b.get("volume", 0) for b in bars]

    r_high = max(highs)
    r_low = min(lows)
    last_close = today["close"]
    if last_close <= 0 or r_low <= 0:
        return None

    range_pct = ((r_high - r_low) / r_low) * 100.0
    if range_pct > max_range_pct:
        return None

    trs = []
    for i in range(1, len(bars)):
        h, l, pc = bars[i]["high"], bars[i]["low"], bars[i - 1]["close"]
        trs.append(max(h - l, abs(h - pc), abs(l - pc)))
    recent_atr = sum(trs[-lookback:]) / max(1, len(trs[-lookback:]))
    prior_slice = trs[-(lookback * 2):-lookback]
    prior_atr = sum(prior_slice) / len(prior_slice) if prior_slice else recent_atr
    atr_ratio = (recent_atr / prior_atr) if prior_atr > 0 else 1.0

    bb_n = min(20, len(closes))
    bb_c = closes[-bb_n:]
    mean = sum(bb_c) / bb_n
    var = sum((x - mean) ** 2 for x in bb_c) / bb_n
    bb_width_pct = ((4.0 * (var ** 0.5)) / mean) * 100.0 if mean > 0 else 99.0

    dma_n = min(50, len(closes))
    dma_val = sum(closes[-dma_n:]) / dma_n
    trend = "ABOVE" if last_close >= dma_val else "BELOW"
    dma_dist_pct = ((last_close - dma_val) / dma_val) * 100.0 if dma_val > 0 else 0.0

    prev_vols = vols[:-1] if len(vols) > 21 else vols
    v20 = sum(prev_vols[-20:]) / max(1, len(prev_vols[-20:]))
    v5 = sum(prev_vols[-5:]) / max(1, len(prev_vols[-5:]))
    vol_dry_ratio = (v5 / v20) if v20 > 0 else 1.0
    today_vol_ratio = (today.get("volume", 0) / v20) if v20 > 0 else 1.0

    dist_high_pct = ((r_high - last_close) / last_close) * 100.0
    dist_low_pct = ((last_close - r_low) / last_close) * 100.0

    if last_close > r_high and today_vol_ratio >= 1.5:
        status = "BREAKOUT LIVE"
    elif last_close < r_low and today_vol_ratio >= 1.5:
        status = "BREAKDOWN LIVE"
    elif dist_high_pct <= 1.2:
        status = "BREAKOUT READY"
    elif dist_low_pct <= 1.2:
        status = "BREAKDOWN READY"
    else:
        status = "CONSOLIDATING"

    score = 0.0
    score += max(0.0, (12.0 - range_pct) * 3.0)
    score += max(0.0, (1.2 - atr_ratio) * 35.0)
    score += max(0.0, (1.2 - vol_dry_ratio) * 25.0)
    if (status.startswith("BREAKOUT") and trend == "ABOVE") or (status.startswith("BREAKDOWN") and trend == "BELOW"):
        score += 15.0
    if status.endswith("LIVE"):
        score += 10.0
    score = min(100, int(round(score)))

    return {
        "symbol": sym,
        "ltp": round(last_close, 2),
        "rangeHigh": round(r_high, 2),
        "rangeLow": round(r_low, 2),
        "rangePct": round(range_pct, 2),
        "bbWidthPct": round(bb_width_pct, 2),
        "atrRatio": round(atr_ratio, 2),
        "volDryRatio": round(vol_dry_ratio, 2),
        "todayVol": int(today.get("volume", 0)),
        "todayVolRatio": round(today_vol_ratio, 2),
        "trend": trend,
        "dmaDistPct": round(dma_dist_pct, 2),
        "distHighPct": round(dist_high_pct, 2),
        "distLowPct": round(dist_low_pct, 2),
        "score": score,
        "status": status,
        "bars": len(win),
    }

@app.get("/api/fno-consolidation")
def api_fno_consolidation(lookback: int = 15, max_range_pct: float = 8.0, force: int = 0):
    import concurrent.futures as _cf, time as _t
    lookback = max(5, min(60, int(lookback)))
    max_range_pct = max(2.0, min(25.0, float(max_range_pct)))
    cache_key = (lookback, round(max_range_pct, 1))
    now = _t.time()

    if not force and cache_key in _CONSOL_CACHE and (now - _CONSOL_CACHE[cache_key]["ts"]) < 900:
        return _CONSOL_CACHE[cache_key]["data"]

    tok = os.getenv("UPSTOX_ACCESS_TOKEN", "").strip()
    eqs = _fno_equities() or []
    results = []
    scanned = 0

    def worker(item):
        try:
            bars = _fetch_daily_candles_upstox(item["instrument_key"], tok, days_back=max(90, lookback * 4))
            return _score_consolidation(item["symbol"], bars, lookback=lookback, max_range_pct=max_range_pct)
        except Exception:
            return None

    with _cf.ThreadPoolExecutor(max_workers=2) as ex:
        for res in ex.map(worker, eqs):
            scanned += 1
            if res:
                results.append(res)

    results.sort(key=lambda r: (-r.get("score", 0), r["rangePct"]))
    payload = {
        "status": "ok",
        "lookback": lookback,
        "maxRangePct": max_range_pct,
        "scanned": scanned,
        "count": len(results),
        "updatedAt": _t.strftime("%H:%M:%S IST"),
        "rows": results,
    }
    _CONSOL_CACHE[cache_key] = {"ts": now, "data": payload}
    return payload



# === STOCK OPTION CHAIN FOR CONSOLIDATION PAGE ===

_GOLDEN_CACHE = {}

def _calc_ema_series(values, period):
    if not values or len(values) < period:
        return []
    k = 2.0 / (period + 1.0)
    ema = [sum(values[:period]) / float(period)]
    for v in values[period:]:
        ema.append((v - ema[-1]) * k + ema[-1])
    return ema

def _eval_golden_cross(item, tok, fast_p=50, slow_p=200, near_pct=1.5):
    import datetime as _dt, json as _json, subprocess as _sp, urllib.parse as _up
    sym = item["symbol"]
    ikey = _up.quote(item["instrument_key"], safe="")
    today = _dt.datetime.now(IST).date()
    from_dt = (today - _dt.timedelta(days=420)).isoformat()
    to_dt = today.isoformat()
    url = f"https://api.upstox.com/v3/historical-candle/{ikey}/days/1/{to_dt}/{from_dt}"
    try:
        raw = _sp.check_output(
            [
                "curl", "-sS", "--max-time", "12",
                "-H", "Accept: application/json",
                "-H", f"Authorization: Bearer {tok}",
                url,
            ],
            text=True,
            stderr=_sp.DEVNULL,
        )
        rows = ((_json.loads(raw).get("data") or {}).get("candles") or [])
    except Exception:
        return None
    if len(rows) < slow_p + 5:
        return None
    rows_sorted = sorted(rows, key=lambda r: str(r[0]))
    closes = [float(r[4]) for r in rows_sorted if len(r) >= 5 and r[4] is not None]
    if len(closes) < slow_p + 5:
        return None

    fast_ema_all = _calc_ema_series(closes, fast_p)
    slow_ema_all = _calc_ema_series(closes, slow_p)
    offset = len(fast_ema_all) - len(slow_ema_all)
    if len(slow_ema_all) < 6 or offset < 0:
        return None

    f_curr = fast_ema_all[-1]
    s_curr = slow_ema_all[-1]
    f_prev = fast_ema_all[-2]
    s_prev = slow_ema_all[-2]
    f_5 = fast_ema_all[-6]
    s_5 = slow_ema_all[-6]
    ltp = closes[-1]

    gap_pct = ((f_curr - s_curr) / s_curr) * 100.0 if s_curr > 0 else 0.0
    prev_gap_pct = ((f_prev - s_prev) / s_prev) * 100.0 if s_prev > 0 else 0.0
    gap_5_pct = ((f_5 - s_5) / s_5) * 100.0 if s_5 > 0 else 0.0

    status = None
    priority = 99
    if f_curr > s_curr and (f_prev <= s_prev or f_5 <= s_5):
        status = "FRESH CROSS"
        priority = 1
    elif f_curr <= s_curr and abs(gap_pct) <= near_pct and gap_pct > gap_5_pct:
        status = "APPROACHING"
        priority = 2
    elif f_curr > s_curr and gap_pct <= max(near_pct * 2.0, 3.0):
        status = "BULLISH"
        priority = 3
    elif f_curr < s_curr and (f_prev >= s_prev or f_5 >= s_5):
        status = "DEATH CROSS"
        priority = 4
    else:
        return None

    return {
        "symbol": sym,
        "ltp": round(ltp, 2),
        "fastEma": round(f_curr, 2),
        "slowEma": round(s_curr, 2),
        "gapPct": round(gap_pct, 2),
        "prevGapPct": round(prev_gap_pct, 2),
        "status": status,
        "priority": priority,
        "bars": len(closes),
    }

@app.get("/api/fno-golden-cross")
def api_fno_golden_cross(fast: int = 50, slow: int = 200, near_pct: float = 1.5, force: int = 0):
    import concurrent.futures as _cf, time as _t, datetime as _dt
    tok = os.getenv("UPSTOX_ACCESS_TOKEN", "").strip()
    if not tok:
        return {"status": "error", "detail": "UPSTOX_ACCESS_TOKEN not set", "rows": []}
    fast = max(5, min(100, int(fast)))
    slow = max(20, min(250, int(slow)))
    near_pct = max(0.2, min(5.0, float(near_pct)))
    cache_key = (fast, slow, round(near_pct, 1))
    now = _t.time()

    if not force and cache_key in _GOLDEN_CACHE and (now - _GOLDEN_CACHE[cache_key]["ts"]) < 900:
        return _GOLDEN_CACHE[cache_key]["data"]

    try:
        eqs = _fno_equities()
    except Exception as exc:
        return {"status": "error", "detail": str(exc), "rows": []}

    rows = []
    with _cf.ThreadPoolExecutor(max_workers=2) as ex:
        futs = [ex.submit(_eval_golden_cross, item, tok, fast, slow, near_pct) for item in eqs]
        for fut in _cf.as_completed(futs):
            res = fut.result()
            if res:
                rows.append(res)

    rows.sort(key=lambda r: (r["priority"], -r["gapPct"]))
    payload = {
        "status": "ok",
        "fast": fast,
        "slow": slow,
        "nearPct": near_pct,
        "scanned": len(eqs),
        "count": len(rows),
        "updatedAt": _dt.datetime.now(IST).strftime("%H:%M:%S IST"),
        "rows": rows,
    }
    _GOLDEN_CACHE[cache_key] = {"ts": now, "data": payload}
    return payload

@app.get("/api/stock-option-chain")
def api_stock_option_chain(symbol: str, expiry: str = ""):
    import json as _json, subprocess as _sp, urllib.parse as _up
    sym = (symbol or "").strip().upper().replace("-EQ", "")
    eqs = _fno_equities() or []
    match = next((e for e in eqs if str(e.get("symbol", "")).upper() == sym), None)
    if not match:
        return {"status": "error", "detail": f"F&O equity not found for {sym}", "rows": [], "expiries": []}

    ikey = match["instrument_key"]
    tok = os.getenv("UPSTOX_ACCESS_TOKEN", "").strip()
    headers = ["-H", "Accept: application/json"]
    if tok:
        headers += ["-H", f"Authorization: Bearer {tok}"]

    enc_k = _up.quote(ikey, safe="")

    # 1. Fetch available expiries for this stock
    expiries = []
    try:
        c_url = f"https://api.upstox.com/v2/option/contract?instrument_key={enc_k}"
        raw_c = _sp.check_output(["curl", "-sS", "--max-time", "10"] + headers + [c_url], text=True, stderr=_sp.DEVNULL)
        c_data = _json.loads(raw_c).get("data") or []
        expiries = sorted({str(x.get("expiry")) for x in c_data if x.get("expiry")})
    except Exception:
        expiries = []

    use_expiry = (expiry or "").strip() or (expiries[0] if expiries else "")
    if not use_expiry:
        return {"status": "error", "detail": f"No option expiries found for {sym}", "rows": [], "expiries": []}

    # 2. Fetch live option chain for the selected expiry
    oc_url = f"https://api.upstox.com/v2/option/chain?instrument_key={enc_k}&expiry_date={_up.quote(use_expiry, safe='')}"
    try:
        raw_oc = _sp.check_output(["curl", "-sS", "--max-time", "12"] + headers + [oc_url], text=True, stderr=_sp.DEVNULL)
        oc_json = _json.loads(raw_oc)
    except Exception as e:
        return {"status": "error", "detail": f"Upstox option chain request failed: {e}", "rows": [], "expiries": expiries}

    items = oc_json.get("data") or []
    rows = []
    total_ce_oi = 0
    total_pe_oi = 0
    spot = 0.0

    for it in items:
        strike = float(it.get("strike_price") or 0)
        if not spot and it.get("underlying_spot_price"):
            spot = float(it.get("underlying_spot_price") or 0)
        ce = (it.get("call_options") or {})
        pe = (it.get("put_options") or {})
        ce_md = ce.get("market_data") or {}
        pe_md = pe.get("market_data") or {}
        ce_gr = ce.get("option_greeks") or {}
        pe_gr = pe.get("option_greeks") or {}

        ce_oi = int(ce_md.get("oi") or 0)
        pe_oi = int(pe_md.get("oi") or 0)
        total_ce_oi += ce_oi
        total_pe_oi += pe_oi

        rows.append({
            "strike": strike,
            "ce": {"instrument_key": ce.get("instrument_key") or ""},
            "pe": {"instrument_key": pe.get("instrument_key") or ""},
            "ceLtp": float(ce_md.get("ltp") or 0),
            "ceOi": ce_oi,
            "ceChgOi": int(ce_md.get("oi", 0) or 0) - int(ce_md.get("prev_oi", 0) or 0),
            "ceVol": int(ce_md.get("volume") or 0),
            "ceIv": round(float(ce_gr.get("iv") or 0), 2),
            "peLtp": float(pe_md.get("ltp") or 0),
            "peOi": pe_oi,
            "peChgOi": int(pe_md.get("oi", 0) or 0) - int(pe_md.get("prev_oi", 0) or 0),
            "peVol": int(pe_md.get("volume") or 0),
            "peIv": round(float(pe_gr.get("iv") or 0), 2),
        })

    rows.sort(key=lambda r: r["strike"])
    pcr = round(total_pe_oi / total_ce_oi, 2) if total_ce_oi > 0 else 0.0
    return {
        "status": "ok",
        "symbol": sym,
        "expiry": use_expiry,
        "expiries": expiries,
        "spot": round(spot, 2),
        "totalCeOi": total_ce_oi,
        "totalPeOi": total_pe_oi,
        "pcr": pcr,
        "rows": rows,
    }



# === REAL UPSTOX PCR / OI + NSE PARTICIPANT EOD ===
_SENTIMENT_METRICS_CACHE = {}
_SENTIMENT_INDEX_KEYS = {
    "NIFTY": "NSE_INDEX|Nifty 50",
    "NIFTY 50": "NSE_INDEX|Nifty 50",
    "BANKNIFTY": "NSE_INDEX|Nifty Bank",
    "NIFTY BANK": "NSE_INDEX|Nifty Bank",
    "FINNIFTY": "NSE_INDEX|Nifty Fin Service",
    "MIDCPNIFTY": "NSE_INDEX|NIFTY MID SELECT",
    "SENSEX": "BSE_INDEX|SENSEX",
    "BANKEX": "BSE_INDEX|BANKEX",
}

@app.get("/api/sentiment-metrics")
def api_sentiment_metrics(index: str = "NIFTY", force: int = 0):
    import csv as _csv, datetime as _dt, io as _io, json as _json, subprocess as _sp, time as _t, urllib.parse as _up
    idx_key = (index or "NIFTY").strip().upper()
    if idx_key not in _SENTIMENT_INDEX_KEYS:
        idx_key = "NIFTY"
    raw_ikey = _SENTIMENT_INDEX_KEYS[idx_key]
    canonical_idx = "NIFTY" if idx_key in ("NIFTY", "NIFTY 50") else ("BANKNIFTY" if idx_key in ("BANKNIFTY", "NIFTY BANK") else idx_key)

    now = _t.time()
    cached = _SENTIMENT_METRICS_CACHE.get(canonical_idx)
    if not force and cached and cached.get("payload") and (now - cached["ts"]) < 60:
        return cached["payload"]

    mkt_status, ist_now = _india_market_status()
    tok = os.getenv("UPSTOX_ACCESS_TOKEN", "").strip()
    hdr = ["-H", "Accept: application/json"]
    if tok:
        hdr += ["-H", f"Authorization: Bearer {tok}"]

    # 1. Real Option Chain OI + PCR from Upstox for selected index
    oi_info = {"status": "unavailable", "index": canonical_idx, "ceOi": 0, "peOi": 0, "cePct": 0.0, "pePct": 0.0, "pcr": 0.0, "expiry": "", "source": "UNAVAILABLE"}
    if tok:
        try:
            ikey = _up.quote(raw_ikey, safe="")
            c_raw = _sp.check_output(["curl", "-sS", "--max-time", "8"] + hdr + [f"https://api.upstox.com/v2/option/contract?instrument_key={ikey}"], text=True, stderr=_sp.DEVNULL)
            exps = sorted({str(x.get("expiry")) for x in (_json.loads(c_raw).get("data") or []) if x.get("expiry")})
            if exps:
                exp = exps[0]
                oc_raw = _sp.check_output(["curl", "-sS", "--max-time", "10"] + hdr + [f"https://api.upstox.com/v2/option/chain?instrument_key={ikey}&expiry_date={exp}"], text=True, stderr=_sp.DEVNULL)
                rows = _json.loads(oc_raw).get("data") or []
                ce_oi = sum(int(((r.get("call_options") or {}).get("market_data") or {}).get("oi") or 0) for r in rows)
                pe_oi = sum(int(((r.get("put_options") or {}).get("market_data") or {}).get("oi") or 0) for r in rows)
                tot = ce_oi + pe_oi
                if tot > 0:
                    oi_info = {
                        "status": "ok",
                        "index": canonical_idx,
                        "expiry": exp,
                        "ceOi": ce_oi,
                        "peOi": pe_oi,
                        "cePct": round((ce_oi / tot) * 100.0, 1),
                        "pePct": round((pe_oi / tot) * 100.0, 1),
                        "pcr": round(pe_oi / ce_oi, 2) if ce_oi else 0.0,
                        "source": "UPSTOX_LIVE" if mkt_status == "LIVE" else "UPSTOX_CLOSE",
                    }
        except Exception:
            pass

    # 2. NSE Participant-wise OI (EOD): Client (Retail) & FII (Institutional)
    participants = {"status": "EOD_UNAVAILABLE", "date": "", "retail": None, "institutional": None}
    try:
        for d_back in range(0, 6):
            d = _dt.date.today() - _dt.timedelta(days=d_back)
            if d.weekday() >= 5:
                continue
            ds = d.strftime("%d%m%Y")
            url = f"https://nsearchives.nseindia.com/content/nsccl/fao_participant_oi_{ds}.csv"
            raw = _sp.check_output([
                "curl", "-sS", "-L", "--max-time", "6",
                "-H", "User-Agent: Mozilla/5.0",
                "-H", "Accept: text/csv",
                url,
            ], text=True, stderr=_sp.DEVNULL)
            if "Client" in raw and "FII" in raw:
                reader = _csv.reader(_io.StringIO(raw))
                for row in reader:
                    if not row:
                        continue
                    label = row[0].strip().upper()
                    if label in ("CLIENT", "FII"):
                        try:
                            nums = [float(x.replace(",", "").strip() or 0) for x in row[1:] if x.strip() != ""]
                            # Standard NSE CSV ends with: Total Long Contracts, Total Short Contracts
                            if len(nums) >= 2:
                                lng, sht = nums[-2], nums[-1]
                                tot = lng + sht
                                if tot > 0:
                                    rec = {
                                        "longPct": round((lng / tot) * 100.0, 1),
                                        "shortPct": round((sht / tot) * 100.0, 1),
                                        "longContracts": int(lng),
                                        "shortContracts": int(sht),
                                    }
                                    if label == "CLIENT":
                                        participants["retail"] = rec
                                    else:
                                        participants["institutional"] = rec
                        except Exception:
                            pass
                if participants["retail"] or participants["institutional"]:
                    participants["status"] = "NSE_EOD"
                    participants["date"] = d.strftime("%Y-%m-%d")
                    break
    except Exception:
        pass

    payload = {
        "updatedAtIst": ist_now,
        "marketStatus": mkt_status,
        "optionsOi": oi_info,
        "participants": participants,
    }
    _SENTIMENT_METRICS_CACHE[canonical_idx] = {"ts": now, "payload": payload}
    return payload



# === GLOBAL MARKETS PANEL (MIRRORS UPSTOX APP GLOBAL INDICES + ECONOMIC INDICATORS) ===
_GLOBAL_MKT_CACHE = {"ts": 0.0, "payload": None}

@app.get("/api/global-markets")
def api_global_markets(force: int = 0):
    import json as _json
    import os as _os
    import time as _time
    import urllib.parse as _up
    import urllib.request as _ur
    from datetime import datetime as _dt, timedelta as _td, timezone as _tz

    now_ts = _time.time()
    cache = getattr(api_global_markets, "_cache", None)
    if not force and cache and (now_ts - cache["ts"] < 20):
        return cache["data"]

    ist = _dt.now(_tz(_td(hours=5, minutes=30)))
    mkt_status = "CLOSED" if (ist.weekday() >= 5) else "LIVE"

    # Upstox Global Instruments (GLOBAL_INDEX & GLOBAL_INDICATOR)
    upstox_indices = [
        ("GIFT NIFTY", "GLOBAL_INDEX|SGX NIFTY", ""),
        ("DOW JONES", "GLOBAL_INDEX|^DJI", ""),
        ("S&P 500", "GLOBAL_INDEX|^GSPC", ""),
        ("US Tech 100", "GLOBAL_INDEX|^IXIC", ""),
        ("FTSE 100", "GLOBAL_INDEX|^FTSE", ""),
        ("CAC 40", "GLOBAL_INDEX|^FCHI", ""),
        ("DAX", "GLOBAL_INDEX|^GDAXI", ""),
        ("NIKKEI 225", "GLOBAL_INDEX|^N225", ""),
    ]
    upstox_econ = [
        ("USD INR", "GLOBAL_INDICATOR|USDINR", "₹"),
        ("Oil (Brent)", "GLOBAL_INDICATOR|BZUSD", "$"),
        ("Oil (WTI)", "GLOBAL_INDICATOR|CLUSD", "$"),
    ]

    token = _os.getenv("UPSTOX_ACCESS_TOKEN", "").strip()
    quotes_map = {}

    if token:
        hdrs = {
            "Accept": "application/json",
            "Authorization": f"Bearer {token}",
            "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
        }
        for _, key, _ in (upstox_indices + upstox_econ):
            qstr = _up.quote(key, safe="")
            url = f"https://api.upstox.com/v3/market-quote/quotes?instrument_key={qstr}"
            try:
                req = _ur.Request(url, headers=hdrs)
                with _ur.urlopen(req, timeout=6) as resp:
                    raw = _json.loads(resp.read().decode("utf-8", errors="ignore"))
                    if raw.get("status") == "success":
                        quotes_map.update(raw.get("data") or {})
            except Exception:
                continue

    def _find_upstox_quote(key):
        if key in quotes_map:
            return quotes_map[key]
        # Upstox V3 often returns keys with ":" instead of "|"
        colon_key = key.replace("|", ":")
        if colon_key in quotes_map:
            return quotes_map[colon_key]
        sym = key.split("|", 1)[-1]
        for k, v in quotes_map.items():
            if k.endswith(sym) or (v.get("instrument_token") == key):
                return v
        return None

    def _format_upstox(name, key, prefix):
        q = _find_upstox_quote(key)
        if not q:
            return None
        price = float(q.get("last_price") or (q.get("ohlc") or {}).get("close") or 0)
        prev = float(q.get("prev_close_price") or (q.get("ohlc") or {}).get("close") or price or 0)
        chg = float(q.get("net_change") if q.get("net_change") is not None else (price - prev))
        pct = (chg / prev * 100.0) if prev else 0.0
        return {
            "name": name,
            "symbol": key.split("|", 1)[-1],
            "prefix": prefix,
            "price": round(price, 2),
            "change": round(chg, 2),
            "changePct": round(pct, 2),
            "source": "UPSTOX",
            "status": mkt_status,
        }

    def fetch_yf_fallback(name, sym, prefix):
        try:
            u = f"https://query1.finance.yahoo.com/v8/finance/chart/{_up.quote(sym)}?interval=1d&range=5d"
            req = _ur.Request(u, headers={"User-Agent": "Mozilla/5.0"})
            data = _json.loads(_ur.urlopen(req, timeout=6).read().decode("utf-8", errors="ignore"))
            res = data["chart"]["result"][0]
            meta = res["meta"]
            price = float(meta.get("regularMarketPrice") or meta.get("previousClose") or 0)
            closes = [c for c in ((res.get("indicators", {}).get("quote") or [{}])[0].get("close") or []) if c is not None]
            if meta.get("previousClose"):
                prev = float(meta["previousClose"])
            elif len(closes) >= 2:
                prev = float(closes[-2])
            else:
                prev = float(meta.get("chartPreviousClose") or price or 0)
            chg = price - prev
            pct = (chg / prev * 100.0) if prev else 0.0
            return {
                "name": name,
                "symbol": sym,
                "prefix": prefix,
                "price": round(price, 2),
                "change": round(chg, 2),
                "changePct": round(pct, 2),
                "source": "YFINANCE_FB",
                "status": mkt_status,
            }
        except Exception:
            return {
                "name": name,
                "symbol": sym,
                "prefix": prefix,
                "price": 0.0,
                "change": 0.0,
                "changePct": 0.0,
                "source": "UNAVAILABLE",
                "status": "CLOSED",
            }

    yf_map = {
        "GIFT NIFTY": "^NSEI",
        "DOW JONES": "^DJI",
        "S&P 500": "^GSPC",
        "US Tech 100": "^IXIC",
        "FTSE 100": "^FTSE",
        "CAC 40": "^FCHI",
        "DAX": "^GDAXI",
        "NIKKEI 225": "^N225",
        "USD INR": "INR=X",
        "Oil (Brent)": "BZ=F",
        "Oil (WTI)": "CL=F",
    }

    indices = []
    for name, key, prefix in upstox_indices:
        row = _format_upstox(name, key, prefix)
        if not row:
            fb_name = "GIFT NIFTY (Proxy)" if name == "GIFT NIFTY" else name
            row = fetch_yf_fallback(fb_name, yf_map[name], prefix)
        indices.append(row)

    economic = []
    for name, key, prefix in upstox_econ:
        row = _format_upstox(name, key, prefix)
        if not row:
            row = fetch_yf_fallback(name, yf_map[name], prefix)
        economic.append(row)

# Move GIFT NIFTY from Global Indices to top of Economic tab
    _gift_rows = [r for r in indices if "GIFT NIFTY" in str(r.get("name", "")).upper()]
    if _gift_rows:
        indices = [r for r in indices if "GIFT NIFTY" not in str(r.get("name", "")).upper()]
        economic = _gift_rows + economic
    payload = {
        "indices": indices,
        "economic": economic,
        "updatedAtIst": ist.strftime("%Y-%m-%d %H:%M:%S IST"),
        "source": "UPSTOX" if quotes_map else "YFINANCE_FB",
    }
    api_global_markets._cache = {"ts": now_ts, "data": payload}
    return payload



# --- Live tick-by-tick candle WebSocket via Upstox Market Quote / V3 Feed ---
from fastapi import WebSocket, WebSocketDisconnect
import asyncio as _asyncio

def _ge_interval_seconds(interval: str) -> int:
    s = (interval or "1minute").strip().lower()
    if s in ("1m", "1minute", "1min"): return 60
    if s in ("5m", "5minute", "5min"): return 300
    if s in ("15m", "15minute", "15min"): return 900
    if s in ("30m", "30minute", "30min"): return 1800
    if s in ("60m", "60minute", "1h", "1hour"): return 3600
    if s in ("d", "1d", "day", "daily"): return 86400
    return 60

@app.websocket("/ws/live-candle")
async def ws_live_candle(ws: WebSocket, instrument_key: str = "NSE_INDEX|Nifty 50", interval: str = "15minute"):
    await ws.accept()
    import json as _json
    import os as _os
    import time as _time
    import urllib.parse as _up
    import urllib.request as _ur

    token = _os.getenv("UPSTOX_ACCESS_TOKEN", "").strip()
    if not token:
        await ws.send_json({"error": "UPSTOX_ACCESS_TOKEN missing"})
        await ws.close()
        return

    bucket_sec = _ge_interval_seconds(interval)
    hdrs = {
        "Accept": "application/json",
        "Authorization": f"Bearer {token}",
        "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    }
    candle = None

    def _fetch_ltp_sync():
        qstr = _up.quote(instrument_key, safe="")
        url = f"https://api.upstox.com/v3/market-quote/ltp?instrument_key={qstr}"
        req = _ur.Request(url, headers=hdrs)
        with _ur.urlopen(req, timeout=4) as resp:
            raw = _json.loads(resp.read().decode("utf-8", errors="ignore"))
        if raw.get("status") != "success":
            return None
        data = raw.get("data") or {}
        q = data.get(instrument_key) or data.get(instrument_key.replace("|", ":")) or next(iter(data.values()), None)
        if not q:
            return None
        ltp = q.get("last_price")
        return float(ltp) if ltp is not None else None

    try:
        while True:
            try:
                ltp = await _asyncio.to_thread(_fetch_ltp_sync)
                if ltp is not None:
                    now_s = int(_time.time())
                    bucket = (now_s // bucket_sec) * bucket_sec
                    if candle is None or candle["time"] != bucket:
                        candle = {"time": bucket, "open": ltp, "high": ltp, "low": ltp, "close": ltp}
                    else:
                        candle["high"] = max(candle["high"], ltp)
                        candle["low"] = min(candle["low"], ltp)
                        candle["close"] = ltp
                    await ws.send_json({"type": "candle", "instrument_key": instrument_key, "interval": interval, "bar": candle})
            except WebSocketDisconnect:
                break
            except Exception as e:
                await ws.send_json({"type": "error", "detail": str(e)})
            await _asyncio.sleep(1.0)
    except WebSocketDisconnect:
        pass


# === LIVE MARKET-DRIVER NEWS (MONEYCONTROL RSS + ET FALLBACK, 2-MIN CACHE) ===
_MARKET_NEWS_CACHE = {"ts": 0.0, "items": [], "source": ""}

def _tag_headline(title: str):
    t = title.lower()
    if any(k in t for k in ("rbi", "repo", "inflation", "rate", "fed", "bond", "yield", "liquidity")):
        return ("RBI / RATES", "#fb7185")
    if any(k in t for k in ("oil", "crude", "brent", "gold", "dollar", "us ", "china", "iran", "global", "nikkei", "nasdaq", "dow")):
        return ("GLOBAL / OIL", "#fb923c")
    if any(k in t for k in ("fii", "fpi", "dii", "inflow", "outflow", "fund")):
        return ("FII / FLOWS", "#a78bfa")
    if any(k in t for k in ("sebi", "nse", "bse", "ipo", "tax", "budget", "govt", "policy")):
        return ("POLICY / SEBI", "#38bdf8")
    if any(k in t for k in ("nifty", "sensex", "bank nifty", "index", "market")):
        return ("INDEX", "#f59e0b")
    return ("STOCKS", "#34d399")

@app.get("/api/market-news")
def get_market_news(limit: int = 8):
    import urllib.request
    import xml.etree.ElementTree as ET
    import html as _html

    now = time.time()
    limit = max(1, min(12, int(limit)))
    if _MARKET_NEWS_CACHE["items"] and (now - _MARKET_NEWS_CACHE["ts"]) < 120:
        return {
            "ok": True,
            "cached": True,
            "source": _MARKET_NEWS_CACHE["source"],
            "updated_at": _MARKET_NEWS_CACHE["ts"],
            "items": _MARKET_NEWS_CACHE["items"][:limit],
        }

    feeds = [
        ("ET Stocks", "https://economictimes.indiatimes.com/markets/stocks/rssfeeds/2146842.cms"),
        ("ET Markets", "https://economictimes.indiatimes.com/markets/rssfeeds/1977021501.cms"),
        ("Moneycontrol Markets", "https://www.moneycontrol.com/rss/marketreports.xml"),
        ("Moneycontrol Economy", "https://www.moneycontrol.com/rss/economy.xml"),
    ]
    items = []
    seen = set()
    used_source = ""
    for src_name, url in feeds:
        try:
            req = urllib.request.Request(
                url,
                headers={"User-Agent": "Mozilla/5.0 (compatible; GodsEyeObserver/1.0)"},
            )
            with urllib.request.urlopen(req, timeout=6) as resp:
                xml_bytes = resp.read()
            root = ET.fromstring(xml_bytes)
            for node in root.findall(".//item"):
                title = _html.unescape(_html.unescape((node.findtext("title") or "").strip())).replace("#39;", "'")
                link = (node.findtext("link") or "").strip()
                pub = (node.findtext("pubDate") or "").strip()
                if not title or title.lower() in seen:
                    continue
                seen.add(title.lower())
                tag, color = _tag_headline(title)
                items.append({
                    "title": title,
                    "link": link,
                    "pubDate": pub,
                    "tag": tag,
                    "color": color,
                    "source": src_name,
                })
                if len(items) >= 12:
                    break
            if items and not used_source:
                used_source = src_name
            if len(items) >= 8:
                break
        except Exception:
            continue

    if items:
        _MARKET_NEWS_CACHE["ts"] = now
        _MARKET_NEWS_CACHE["items"] = items
        _MARKET_NEWS_CACHE["source"] = used_source or "Moneycontrol RSS"
        return {
            "ok": True,
            "cached": False,
            "source": _MARKET_NEWS_CACHE["source"],
            "updated_at": now,
            "items": items[:limit],
        }

    return {
        "ok": False,
        "cached": False,
        "source": "unavailable",
        "updated_at": now,
        "items": [],
    }

# === CROSSOVER SCREENER (MILESTONE 1: SWING GOLDEN CROSS) ===
_SCREENER_SWING_CACHE = {}

def _fetch_daily_ohlcv_v3(ikey: str, tok: str, days_back: int = 420):
    import time as _tm; _tm.sleep(0.08)
    import datetime as _dt, json as _json, subprocess as _sp, urllib.parse as _up
    ikey_enc = _up.quote(ikey, safe="")
    today = _dt.datetime.now(IST).date()
    from_dt = (today - _dt.timedelta(days=days_back)).isoformat()
    to_dt = today.isoformat()
    url = f"https://api.upstox.com/v3/historical-candle/{ikey_enc}/days/1/{to_dt}/{from_dt}"
    raw = _sp.check_output(
        [
            "curl", "-sS", "--max-time", "12",
            "-H", "Accept: application/json",
            "-H", f"Authorization: Bearer {tok}",
            url,
        ],
        text=True,
        stderr=_sp.DEVNULL,
    )
    rows = ((_json.loads(raw).get("data") or {}).get("candles") or [])
    out = []
    for r in rows:
        if len(r) < 5 or r[4] is None:
            continue
        out.append({
            "date": str(r[0])[:10],
            "open": float(r[1]),
            "high": float(r[2]),
            "low": float(r[3]),
            "close": float(r[4]),
            "volume": float(r[5]) if len(r) >= 6 and r[5] is not None else 0.0,
        })
    out.sort(key=lambda x: x["date"])
    return out

@app.get("/api/screener/swing")
def api_screener_swing(capital: float = 1000000.0, force: int = 0):
    import concurrent.futures as _cf, time as _t, datetime as _dt
    from screener_config import CFG
    from screener_engine import (
        calc_ema,
        evaluate_swing_golden,
        filter_completed_daily_candles,
    )

    tok = os.getenv("UPSTOX_ACCESS_TOKEN", "").strip()
    if not tok:
        return {"status": "error", "detail": "UPSTOX_ACCESS_TOKEN not set in server env.", "rows": []}

    capital = max(10000.0, float(capital or CFG.default_capital))
    cache_key = round(capital, 2)
    now = _t.time()
    if not force and cache_key in _SCREENER_SWING_CACHE and (now - _SCREENER_SWING_CACHE[cache_key]["ts"]) < CFG.swing_cache_ttl:
        return _SCREENER_SWING_CACHE[cache_key]["data"]

    try:
        eqs = _fno_equities()
        if not eqs:
            raise RuntimeError("Empty F&O stock list returned.")
    except Exception as exc:
        return {"status": "error", "detail": f"Failed to load NSE F&O universe: {exc}", "rows": []}

    try:
        nifty_raw = _fetch_daily_ohlcv_v3("NSE_INDEX|Nifty 50", tok, days_back=220)
        nifty_done = filter_completed_daily_candles(nifty_raw)
        if len(nifty_done) < CFG.rs_lookback_days + 5:
            return {"status": "error", "detail": "Insufficient Nifty 50 daily candles for regime check.", "rows": []}
        nifty_closes = [c["close"] for c in nifty_done]
        nifty_ema50 = calc_ema(nifty_closes, CFG.ema_slow)
        nifty_close = nifty_closes[-1]
        nifty_ema50_val = nifty_ema50[-1]
        nifty_ok_long = nifty_close > nifty_ema50_val
        nifty_ret_3m = ((nifty_close - nifty_closes[-(CFG.rs_lookback_days + 1)]) / nifty_closes[-(CFG.rs_lookback_days + 1)]) * 100.0
    except Exception as exc:
        return {"status": "error", "detail": f"Failed to fetch Nifty 50 regime data: {exc}", "rows": []}

    rows = []
    errors = 0

    def _scan_one(item):
        sym = item["symbol"]
        lot = item.get("lot_size") or item.get("lotSize")
        try:
            lot = int(lot) if lot else None
        except Exception:
            lot = None
        candles = _fetch_daily_ohlcv_v3(item["instrument_key"], tok, days_back=760)
        return evaluate_swing_golden(
            symbol=sym,
            candles=candles,
            nifty_ok_long=nifty_ok_long,
            nifty_ret_3m=nifty_ret_3m,
            capital=capital,
            lot_size=lot,
        )

    if nifty_ok_long:
        with _cf.ThreadPoolExecutor(max_workers=2) as ex:
            futs = [ex.submit(_scan_one, item) for item in eqs]
            for fut in _cf.as_completed(futs):
                try:
                    res = fut.result()
                    if res:
                        rows.append(res)
                except Exception:
                    errors += 1

    rows.sort(key=lambda r: r.get("relStrength", 0.0), reverse=True)
    payload = {
        "status": "ok",
        "mode": "swing",
        "tab": "golden",
        "capital": capital,
        "niftyClose": round(nifty_close, 2),
        "niftyEma50": round(nifty_ema50_val, 2),
        "niftyOkLong": nifty_ok_long,
        "niftyRet3m": round(nifty_ret_3m, 2),
        "scanned": len(eqs),
        "errors": errors,
        "count": len(rows),
        "updatedAt": _dt.datetime.now(IST).strftime("%Y-%m-%d %H:%M:%S IST"),
        "rows": rows,
        "golden": rows,
        "death": [],
        "approaching_golden": [],
        "approaching_death": [],
    }
    _SCREENER_SWING_CACHE[cache_key] = {"ts": now, "data": payload}
    return payload

# === CROSSOVER SCREENER: FULL SWING + INTRADAY (NO PLACEHOLDERS) ===
_SCREENER_INTRADAY_CACHE = {}

def _fetch_intraday_ohlcv_v3(ikey: str, tok: str, unit: str, interval: int, days_back: int = 12):
    import time as _tm; _tm.sleep(0.08)
    import datetime as _dt, json as _json, subprocess as _sp, urllib.parse as _up
    ikey_enc = _up.quote(ikey, safe="")
    today = _dt.datetime.now(IST).date()
    from_dt = (today - _dt.timedelta(days=days_back)).isoformat()
    to_dt = today.isoformat()
    url = f"https://api.upstox.com/v3/historical-candle/{ikey_enc}/{unit}/{interval}/{to_dt}/{from_dt}"
    raw = _sp.check_output(
        [
            "curl", "-sS", "--max-time", "12",
            "-H", "Accept: application/json",
            "-H", f"Authorization: Bearer {tok}",
            url,
        ],
        text=True,
        stderr=_sp.DEVNULL,
    )
    rows = ((_json.loads(raw).get("data") or {}).get("candles") or [])
    out = []
    for r in rows:
        if len(r) < 5 or r[4] is None:
            continue
        out.append({
            "time": str(r[0]),
            "open": float(r[1]),
            "high": float(r[2]),
            "low": float(r[3]),
            "close": float(r[4]),
            "volume": float(r[5]) if len(r) >= 6 and r[5] is not None else 0.0,
        })
    out.sort(key=lambda x: x["time"])
    return out

@app.get("/api/screener/swing-all")
def api_screener_swing_all(capital: float = 1000000.0, force: int = 0):
    import concurrent.futures as _cf, time as _t, datetime as _dt
    from screener_config import CFG
    from screener_engine import calc_ema, evaluate_swing_all, filter_completed_daily_candles

    tok = os.getenv("UPSTOX_ACCESS_TOKEN", "").strip()
    if not tok:
        return {"status": "error", "detail": "UPSTOX_ACCESS_TOKEN not set in server env."}

    cache_key = f"all:{round(capital, 2)}"
    now = _t.time()
    if not force and cache_key in _SCREENER_SWING_CACHE and (now - _SCREENER_SWING_CACHE[cache_key]["ts"]) < CFG.swing_cache_ttl:
        return _SCREENER_SWING_CACHE[cache_key]["data"]

    try:
        eqs = _fno_equities()
        if not eqs:
            raise RuntimeError("Empty F&O stock list returned.")
    except Exception as exc:
        return {"status": "error", "detail": f"Failed to load NSE F&O universe: {exc}"}

    try:
        nifty_raw = _fetch_daily_ohlcv_v3("NSE_INDEX|Nifty 50", tok, days_back=220)
        nifty_done = filter_completed_daily_candles(nifty_raw)
        nifty_closes = [c["close"] for c in nifty_done]
        nifty_ema50_val = calc_ema(nifty_closes, CFG.ema_slow)[-1]
        nifty_close = nifty_closes[-1]
        nifty_ok_long = nifty_close > nifty_ema50_val
        nifty_ok_short = nifty_close < nifty_ema50_val
        nifty_ret_3m = ((nifty_close - nifty_closes[-(CFG.rs_lookback_days + 1)]) / nifty_closes[-(CFG.rs_lookback_days + 1)]) * 100.0
    except Exception as exc:
        return {"status": "error", "detail": f"Failed to fetch Nifty 50 regime data: {exc}"}

    buckets = {"golden": [], "death": [], "approaching_golden": [], "approaching_death": []}
    errors = 0

    def _scan(item):
        lot = item.get("lot_size") or item.get("lotSize")
        try:
            lot = int(lot) if lot else None
        except Exception:
            lot = None
        candles = _fetch_daily_ohlcv_v3(item["instrument_key"], tok, days_back=760)
        return evaluate_swing_all(
            symbol=item["symbol"],
            candles=candles,
            nifty_ok_long=nifty_ok_long,
            nifty_ok_short=nifty_ok_short,
            nifty_ret_3m=nifty_ret_3m,
            capital=capital,
            lot_size=lot,
        )

    with _cf.ThreadPoolExecutor(max_workers=2) as ex:
        futs = [ex.submit(_scan, item) for item in eqs]
        for fut in _cf.as_completed(futs):
            try:
                res = fut.result()
                for k, v in res.items():
                    if v:
                        buckets[k].append(v)
            except Exception:
                errors += 1

    for k in buckets:
        buckets[k].sort(key=lambda r: r.get("relStrength", 0.0), reverse=("death" not in k))

    payload = {
        "status": "ok",
        "mode": "swing",
        "niftyClose": round(nifty_close, 2),
        "niftyEma50": round(nifty_ema50_val, 2),
        "niftyOkLong": nifty_ok_long,
        "niftyRet3m": round(nifty_ret_3m, 2),
        "scanned": len(eqs),
        "errors": errors,
        "updatedAt": _dt.datetime.now(IST).strftime("%Y-%m-%d %H:%M:%S IST"),
        **buckets,
    }
    _SCREENER_SWING_CACHE[cache_key] = {"ts": now, "data": payload}
    return payload

@app.get("/api/screener/intraday")
def api_screener_intraday(capital: float = 1000000.0, force: int = 0):
    import concurrent.futures as _cf, time as _t, datetime as _dt
    from screener_config import CFG
    from screener_engine import calc_ema, evaluate_intraday_all, filter_completed_daily_candles

    tok = os.getenv("UPSTOX_ACCESS_TOKEN", "").strip()
    if not tok:
        return {"status": "error", "detail": "UPSTOX_ACCESS_TOKEN not set in server env."}

    cache_key = f"intra:{round(capital, 2)}"
    now = _t.time()
    if not force and cache_key in _SCREENER_INTRADAY_CACHE and (now - _SCREENER_INTRADAY_CACHE[cache_key]["ts"]) < 300:
        return _SCREENER_INTRADAY_CACHE[cache_key]["data"]

    try:
        eqs = _fno_equities()
        if not eqs:
            raise RuntimeError("Empty F&O stock list returned.")
    except Exception as exc:
        return {"status": "error", "detail": f"Failed to load NSE F&O universe: {exc}"}

    try:
        nifty_raw = _fetch_daily_ohlcv_v3("NSE_INDEX|Nifty 50", tok, days_back=220)
        nifty_done = filter_completed_daily_candles(nifty_raw)
        nifty_closes = [c["close"] for c in nifty_done]
        nifty_ema50_val = calc_ema(nifty_closes, CFG.ema_slow)[-1]
        nifty_close = nifty_closes[-1]
        nifty_ok_long = nifty_close > nifty_ema50_val
        nifty_ok_short = nifty_close < nifty_ema50_val
        nifty_ret_3m = ((nifty_close - nifty_closes[-(CFG.rs_lookback_days + 1)]) / nifty_closes[-(CFG.rs_lookback_days + 1)]) * 100.0
    except Exception as exc:
        return {"status": "error", "detail": f"Failed to fetch Nifty 50 regime data: {exc}"}

    buckets = {"golden": [], "death": [], "approaching_golden": [], "approaching_death": []}
    errors = 0

    def _scan(item):
        lot = item.get("lot_size") or item.get("lotSize")
        try:
            lot = int(lot) if lot else None
        except Exception:
            lot = None
        c15 = _fetch_intraday_ohlcv_v3(item["instrument_key"], tok, "minutes", 15, days_back=15)
        c1h = _fetch_intraday_ohlcv_v3(item["instrument_key"], tok, "minutes", 60, days_back=60)
        return evaluate_intraday_all(
            symbol=item["symbol"],
            candles_15m=c15,
            candles_1h=c1h,
            nifty_ok_long=nifty_ok_long,
            nifty_ok_short=nifty_ok_short,
            capital=capital,
            lot_size=lot,
        )

    with _cf.ThreadPoolExecutor(max_workers=2) as ex:
        futs = [ex.submit(_scan, item) for item in eqs]
        for fut in _cf.as_completed(futs):
            try:
                res = fut.result()
                for k, v in res.items():
                    if v:
                        buckets[k].append(v)
            except Exception:
                errors += 1

    for k in buckets:
        buckets[k].sort(key=lambda r: r.get("relStrength", 0.0), reverse=("death" not in k))

    payload = {
        "status": "ok",
        "mode": "intraday",
        "niftyClose": round(nifty_close, 2),
        "niftyEma50": round(nifty_ema50_val, 2),
        "niftyOkLong": nifty_ok_long,
        "niftyRet3m": round(nifty_ret_3m, 2),
        "scanned": len(eqs),
        "errors": errors,
        "updatedAt": _dt.datetime.now(IST).strftime("%Y-%m-%d %H:%M:%S IST"),
        **buckets,
    }
    _SCREENER_INTRADAY_CACHE[cache_key] = {"ts": now, "data": payload}
    return payload


# === PRINCIPAL FIX: SAFE, RATE-LIMITED, CACHED UPSTOX FETCHERS ===
import threading as _ge_threading
import time as _ge_time
import json as _ge_json
import subprocess as _ge_sp
import urllib.parse as _ge_up
import datetime as _ge_dt
from pathlib import Path as _GePath

_GE_RATE_LOCK = _ge_threading.Lock()
_GE_LAST_CALL_TS = 0.0
_GE_MIN_INTERVAL = 0.15  # ~6.6 req/sec global cap
_GE_CANDLE_CACHE = {}    # key -> (ts, data)
_GE_DISK_CACHE = _GePath("/tmp/gods_eye_screener_cache.json")

class _UpstoxHTTPError(RuntimeError):
    def __init__(self, status: int, message: str, retry_after: str = ""):
        super().__init__(message)
        self.status = status
        self.retry_after = retry_after

def _ge_upstox_get_json(url: str, tok: str, timeout: int = 12):
    global _GE_LAST_CALL_TS
    with _GE_RATE_LOCK:
        wait = _GE_MIN_INTERVAL - (_ge_time.monotonic() - _GE_LAST_CALL_TS)
        if wait > 0:
            _ge_time.sleep(wait)
        _GE_LAST_CALL_TS = _ge_time.monotonic()

    raw = _ge_sp.check_output(
        [
            "curl", "-sS", "--max-time", str(timeout),
            "-w", "\n__HTTP_STATUS__:%{http_code}",
            "-H", "Accept: application/json",
            "-H", f"Authorization: Bearer {tok}",
            url,
        ],
        text=True,
        stderr=_ge_sp.DEVNULL,
    )
    body, _, code_str = raw.rpartition("\n__HTTP_STATUS__:")
    status = int(code_str.strip()) if code_str.strip().isdigit() else 0
    if status == 429:
        raise _UpstoxHTTPError(429, "Upstox rate limit (HTTP 429). Wait a few minutes before rescanning.")
    if status == 401:
        raise _UpstoxHTTPError(401, "Upstox access token expired/unauthorized (HTTP 401).")
    if status != 200:
        raise _UpstoxHTTPError(status, f"Upstox HTTP {status}: {body[:160].strip()}")
    if not body.strip().startswith("{"):
        raise _UpstoxHTTPError(status, f"Upstox returned non-JSON response: {body[:160].strip()}")
    return _ge_json.loads(body)

def _ge_load_disk_cache():
    try:
        if _GE_DISK_CACHE.exists():
            return _ge_json.loads(_GE_DISK_CACHE.read_text(encoding="utf-8"))
    except Exception:
        pass
    return {}

def _ge_save_disk_cache(key: str, payload: dict):
    try:
        data = _ge_load_disk_cache()
        data[key] = payload
        _GE_DISK_CACHE.write_text(_ge_json.dumps(data), encoding="utf-8")
    except Exception:
        pass

def _fetch_daily_ohlcv_v3(ikey: str, tok: str, days_back: int = 420):
    now = _ge_time.time()
    ck = ("d", ikey, days_back)
    hit = _GE_CANDLE_CACHE.get(ck)
    if hit and (now - hit[0]) < 21600:  # 6h cache
        return hit[1]
    ikey_enc = _ge_up.quote(ikey, safe="")
    today = _ge_dt.datetime.now(IST).date()
    from_dt = (today - _ge_dt.timedelta(days=days_back)).isoformat()
    to_dt = today.isoformat()
    url = f"https://api.upstox.com/v3/historical-candle/{ikey_enc}/days/1/{to_dt}/{from_dt}"
    parsed = _ge_upstox_get_json(url, tok)
    rows = ((parsed.get("data") or {}).get("candles") or [])
    out = []
    for r in rows:
        if len(r) < 5 or r[4] is None:
            continue
        out.append({
            "date": str(r[0])[:10],
            "open": float(r[1]),
            "high": float(r[2]),
            "low": float(r[3]),
            "close": float(r[4]),
            "volume": float(r[5]) if len(r) >= 6 and r[5] is not None else 0.0,
        })
    out.sort(key=lambda x: x["date"])
    _GE_CANDLE_CACHE[ck] = (now, out)
    return out

def _fetch_intraday_ohlcv_v3(ikey: str, tok: str, unit: str, interval: int, days_back: int = 12):
    now = _ge_time.time()
    ck = ("i", ikey, unit, interval, days_back)
    hit = _GE_CANDLE_CACHE.get(ck)
    if hit and (now - hit[0]) < 300:  # 5m cache
        return hit[1]
    ikey_enc = _ge_up.quote(ikey, safe="")
    today = _ge_dt.datetime.now(IST).date()
    from_dt = (today - _ge_dt.timedelta(days=days_back)).isoformat()
    to_dt = today.isoformat()
    url = f"https://api.upstox.com/v3/historical-candle/{ikey_enc}/{unit}/{interval}/{to_dt}/{from_dt}"
    parsed = _ge_upstox_get_json(url, tok)
    rows = ((parsed.get("data") or {}).get("candles") or [])
    out = []
    for r in rows:
        if len(r) < 5 or r[4] is None:
            continue
        out.append({
            "time": str(r[0]),
            "open": float(r[1]),
            "high": float(r[2]),
            "low": float(r[3]),
            "close": float(r[4]),
            "volume": float(r[5]) if len(r) >= 6 and r[5] is not None else 0.0,
        })
    out.sort(key=lambda x: x["time"])
    _GE_CANDLE_CACHE[ck] = (now, out)
    return out




# === F&O LOT SIZE ENDPOINT ===
_GE_LOT_MAP = {"ts": 0.0, "map": {}}

_GE_INDEX_ALIASES = {
    "NIFTY 50": "NIFTY",
    "NIFTY50": "NIFTY",
    "NIFTY BANK": "BANKNIFTY",
    "BANK NIFTY": "BANKNIFTY",
    "NIFTY FIN SERVICE": "FINNIFTY",
    "FIN NIFTY": "FINNIFTY",
    "NIFTY MID SELECT": "MIDCPNIFTY",
    "MIDCAP NIFTY": "MIDCPNIFTY",
}

def _get_fno_lot_map():
    import time, gzip, json, urllib.request
    now = time.time()
    if _GE_LOT_MAP["map"] and (now - _GE_LOT_MAP["ts"]) < 21600:
        return _GE_LOT_MAP["map"]
    req = urllib.request.Request(
        "https://assets.upstox.com/market-quote/instruments/exchange/NSE.json.gz",
        headers={"User-Agent": "Mozilla/5.0", "Accept-Encoding": "gzip"},
    )
    with urllib.request.urlopen(req, timeout=25) as r:
        raw = r.read()
    try:
        raw = gzip.decompress(raw)
    except Exception:
        pass
    rows = json.loads(raw.decode("utf-8"))

    # Pick the nearest active expiry CE/PE/FUT lot size per underlying_symbol
    best = {}  # sym -> (expiry_ms, lot_size)
    now_ms = int(now * 1000)
    for x in rows:
        if x.get("segment") != "NSE_FO":
            continue
        itype = (x.get("instrument_type") or "").upper()
        if itype not in ("CE", "PE", "FUT"):
            continue
        sym = (x.get("underlying_symbol") or "").strip().upper()
        ls = x.get("lot_size")
        exp = x.get("expiry") or 0
        if not sym or not ls or exp < now_ms:
            continue
        sym = _GE_INDEX_ALIASES.get(sym, sym)
        ls_int = int(ls)
        if sym not in best or exp < best[sym][0]:
            best[sym] = (exp, ls_int)

    out = {sym: val[1] for sym, val in best.items()}
    if out:
        _GE_LOT_MAP["ts"] = now
        _GE_LOT_MAP["map"] = out
    return out

@app.get("/api/fno/lot-size")
def api_fno_lot_size(symbol: str = ""):
    raw = symbol.strip().upper().replace("NSE:", "").strip()
    sym = _GE_INDEX_ALIASES.get(raw, raw)
    # Strip trailing strike/expiry if an option symbol is passed
    for idx_sym in ("BANKNIFTY", "FINNIFTY", "MIDCPNIFTY", "NIFTYNXT50", "NIFTY"):
        if sym.startswith(idx_sym):
            sym = idx_sym
            break
    m = _get_fno_lot_map()
    if sym:
        return {"symbol": sym, "lotSize": m.get(sym)}
    return {"count": len(m), "lots": m}


# === GE_TOKEN_MANAGER_V1 ===
import hmac as _hmac
from fastapi import Request as _GeRequest

def _ge_mask_token(tok: str) -> str:
    tok = (tok or "").strip()
    if not tok:
        return ""
    if len(tok) <= 8:
        return "••••"
    return f"••••{tok[-4:]}"

def _ge_check_admin_pin(pin: str) -> None:
    expected = os.environ.get("GODS_EYE_ADMIN_PIN", "").strip()
    if expected and not _hmac.compare_digest((pin or "").strip(), expected):
        raise HTTPException(status_code=403, detail="Invalid Admin PIN")

@app.get("/api/token/status")
async def ge_token_status():
    tok = _get_upstox_token_for_snapshot()
    return {
        "configured": bool(tok),
        "masked": _ge_mask_token(tok),
        "admin_pin_required": bool(os.environ.get("GODS_EYE_ADMIN_PIN", "").strip()),
    }

@app.post("/api/token")
async def ge_save_token(request: _GeRequest):
    body = await request.json()
    _ge_check_admin_pin(str(body.get("pin", "")))
    tok = str(body.get("token", "")).strip()
    if len(tok) < 20:
        raise HTTPException(status_code=400, detail="Token looks too short. Paste the full Upstox access token.")

    # 1. Update live in-memory env & module globals (zero restart needed)
    os.environ["UPSTOX_ACCESS_TOKEN"] = tok
    for gname in ("UPSTOX_ACCESS_TOKEN", "ACCESS_TOKEN", "UPSTOX_TOKEN"):
        if gname in globals() and isinstance(globals()[gname], str):
            globals()[gname] = tok

    # 2. Persist securely to disk with chmod 600
    tf = Path("upstox_token.txt")
    tf.write_text(tok + "\n", encoding="utf-8")
    try:
        os.chmod(tf, 0o600)
    except Exception:
        pass

    # 3. Bust snapshot cache so fresh data loads immediately
    try:
        _SNAPSHOT_CACHE["ts"] = 0.0
    except Exception:
        pass

    return {"status": "ok", "configured": True, "masked": _ge_mask_token(tok)}

@app.post("/api/token/test")
async def ge_test_token(request: _GeRequest):
    body = await request.json()
    _ge_check_admin_pin(str(body.get("pin", "")))
    tok = str(body.get("token", "")).strip() or _get_upstox_token_for_snapshot()
    if not tok:
        return {"ok": False, "detail": "No token configured or provided."}

    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.get(
                "https://api.upstox.com/v2/user/profile",
                headers={"Authorization": f"Bearer {tok}", "Accept": "application/json"},
            )
        if resp.status_code == 200:
            data = resp.json().get("data") or {}
            return {
                "ok": True,
                "user_name": data.get("user_name") or "Connected",
                "user_id": data.get("user_id") or "",
            }
        return {"ok": False, "status_code": resp.status_code, "detail": f"Upstox returned HTTP {resp.status_code} (token expired or invalid)."}
    except Exception as e:
        return {"ok": False, "detail": f"Connection failed: {e}"}
