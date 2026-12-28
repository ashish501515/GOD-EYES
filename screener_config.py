# Single source of truth for all Crossover Screener thresholds and settings.
from dataclasses import dataclass

@dataclass(frozen=True)
class ScreenerConfig:
    timezone: str = "Asia/Kolkata"
    cross_lookback_bars: int = 3
    results_block_days: int = 3
    max_per_sector: int = 2

    # Indicator periods
    ema_fast: int = 20
    ema_slow: int = 50
    ema_trend: int = 200
    ema_trend_slope_lookback: int = 20
    adx_period: int = 14
    atr_period: int = 14
    vol_avg_lookback: int = 20
    rs_lookback_days: int = 63  # ~3 months of trading days

    # Common filters
    max_atr_from_ema20: float = 2.0
    min_price: float = 100.0
    min_avg_vol_20d: int = 500_000
    min_vol_ratio: float = 1.5
    min_adx: float = 20.0

    # Approaching gap thresholds (%)
    swing_approach_gap_pct: float = 1.0
    swing_approach_slope_bars: int = 3
    intraday_approach_gap_pct: float = 0.5
    intraday_approach_slope_bars: int = 3

    # Intraday session rules (IST)
    intraday_signal_start: str = "09:45"
    intraday_signal_end: str = "14:30"
    intraday_exit_time: str = "15:10"

    # Trade plan & risk management
    atr_stop_mult: float = 1.5
    target_r_mult: float = 2.0
    risk_per_trade: float = 0.005  # 0.5% of capital
    default_capital: float = 1_000_000.0
    max_positions_per_sector: int = 2
    earnings_block_trading_days: int = 3

    # Cache TTL (seconds)
    swing_cache_ttl: int = 900

CFG = ScreenerConfig()
