const { useState, useEffect, useMemo, useRef } = React;

const fmtNum = (v, d = 2) =>
  typeof v === "number" && Number.isFinite(v)
    ? v.toLocaleString("en-IN", { minimumFractionDigits: d, maximumFractionDigits: d })
    : "—";

const fmtPct = (v) =>
  typeof v === "number" && Number.isFinite(v)
    ? `${v > 0 ? "+" : ""}${fmtNum(v, 2)}%`
    : "—";

function RingGauge({ pct = 83, label = "ACTIVE", color = "#22D3EE", size = 78 }) {
  const r = (size - 10) / 2;
  const c = 2 * Math.PI * r;
  const clamped = Math.max(0, Math.min(100, Number(pct) || 0));
  const offset = c * (1 - clamped / 100);
  return (
    <div className="relative flex items-center justify-center" style={{ width: size, height: size }}>
      <svg width={size} height={size} className="-rotate-90">
        <circle cx={size / 2} cy={size / 2} r={r} stroke="#1E293B" strokeWidth="6" fill="none" />
        <circle
          cx={size / 2}
          cy={size / 2}
          r={r}
          stroke={color}
          strokeWidth="6"
          strokeLinecap="round"
          strokeDasharray={c}
          strokeDashoffset={offset}
          fill="none"
        />
      </svg>
      <div className="absolute text-center leading-tight">
        <div className="font-mono font-bold text-xs text-slate-100">{label}</div>
      </div>
    </div>
  );
}

function Sparkline({ series = [], positive = true }) {
  const data = Array.isArray(series) && series.length >= 2 ? series : null;
  if (!data) {
    return (
      <div className="h-10 rounded border border-dashed border-slate-800/90 flex items-center justify-center text-[9px] text-slate-500">
        No intraday series
      </div>
    );
  }
  const w = 180;
  const h = 40;
  const min = Math.min(...data);
  const max = Math.max(...data);
  const span = max - min || 1;
  const pts = data
    .map((val, idx) => {
      const x = (idx / (data.length - 1)) * w;
      const y = h - 4 - ((val - min) / span) * (h - 8);
      return `${x.toFixed(1)},${y.toFixed(1)}`;
    })
    .join(" ");
  const stroke = positive ? "#10B981" : "#EF4444";
  return (
    <svg viewBox={`0 0 ${w} ${h}`} className="w-full h-10 overflow-visible">
      <line x1="0" y1={h / 2} x2={w} y2={h / 2} stroke="#1E293B" strokeDasharray="2 3" strokeWidth="1" />
      <polyline fill="none" stroke={stroke} strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" points={pts} />
    </svg>
  );
}

function BarPair({ topLabel, topPct, topColor, bottomLabel, bottomPct, bottomColor, footer }) {
  return (
    <div className="space-y-2 text-[10px]">
      <div>
        <div className="flex justify-between text-slate-400 mb-1">
          <span>{topLabel}</span>
          <span className="font-mono text-slate-200">{topPct}%</span>
        </div>
        <div className="h-2 rounded bg-slate-800 overflow-hidden">
          <div className="h-full" style={{ width: `${Math.max(0, Math.min(100, topPct))}%`, background: topColor }} />
        </div>
      </div>
      <div>
        <div className="flex justify-between text-slate-400 mb-1">
          <span>{bottomLabel}</span>
          <span className="font-mono text-slate-200">{bottomPct}%</span>
        </div>
        <div className="h-2 rounded bg-slate-800 overflow-hidden">
          <div className="h-full" style={{ width: `${Math.max(0, Math.min(100, bottomPct))}%`, background: bottomColor }} />
        </div>
      </div>
      {footer && <div className="pt-1 border-t border-slate-800/70 text-[10px] font-semibold">{footer}</div>}
    </div>
  );
}

function InstrumentCard({ item, active, onClick }) {
  const score = typeof item?.sentimentScore === "number" ? item.sentimentScore : typeof item?.score === "number" ? item.score : (item?.changePct ?? 0) * 5;
  const clampedScore = Math.max(-10, Math.min(10, Number(score) || 0));
  const pos = (item?.changePct ?? clampedScore) >= 0;
  const accent = pos ? "border-emerald-500/40" : "border-rose-500/40";
  const textTone = pos ? "text-emerald-400" : "text-rose-400";
  const label = item?.regimeLabel || (clampedScore >= 6 ? "EXTREMELY BULLISH" : clampedScore >= 1.5 ? "BULLISH" : clampedScore <= -6 ? "EXTREMELY BEARISH" : clampedScore <= -1.5 ? "BEARISH" : "NEUTRAL");

  return (
    <button
      onClick={onClick}
      className={`text-left rounded-lg border px-2 py-1.5 transition bg-[#0C1422]/95 hover:bg-[#101B2E] flex flex-col justify-between min-h-[78px] ${
        active ? "border-sky-400 ring-1 ring-sky-400/50" : accent
      }`}
    >
      <div>
        <div className="flex items-center justify-between gap-2">
          <span className="text-[10px] font-bold tracking-wide text-slate-100">{item.symbol}</span>
          <span className={`text-[9px] font-mono ${pos ? "text-emerald-300" : "text-rose-300"}`}>
            {fmtNum(item.price)} ({fmtPct(item.changePct)})
          </span>
        </div>
        <div className={`text-lg font-mono font-extrabold mt-0.5 leading-none ${textTone}`}>
          {clampedScore > 0 ? `+${clampedScore.toFixed(1)}` : clampedScore.toFixed(1)}
        </div>
        <div className={`text-[9px] font-bold tracking-wide mt-0.5 ${textTone}`}>{label}</div>
        <div className="text-[9px] text-slate-400 mt-0.5 truncate">{item.source || "LIVE FEED"}</div>
      </div>

      <div className="mt-2">
<div className="mt-1.5 flex items-center justify-between">
<span className="text-[9px] text-slate-500 font-mono uppercase">{item.source || "LIVE"}</span>
          <span className="text-[9px] text-slate-500 font-mono">{item.interval || "15m"}</span>
        </div>
      </div>
    </button>
  );
}

function calcStandardPivots(bars) {
  if (!Array.isArray(bars) || bars.length < 2) return [];
  const istDay = (t) => {
    if (typeof t === "string") return t.slice(0, 10);
    if (t && typeof t === "object" && t.year) {
      return `${t.year}-${String(t.month).padStart(2, "0")}-${String(t.day).padStart(2, "0")}`;
    }
    const ms = typeof t === "number" ? (t > 1e12 ? t : t * 1000) : NaN;
    return isFinite(ms) ? new Date(ms).toLocaleDateString("en-CA", { timeZone: "Asia/Kolkata" }) : "";
  };

  const byDay = new Map();
  for (const b of bars) {
    if (!b || b.time == null) continue;
    const d = istDay(b.time);
    if (!d) continue;
    if (!byDay.has(d)) byDay.set(d, []);
    byDay.get(d).push(b);
  }
  const days = Array.from(byDay.keys()).sort();
  if (days.length < 2) return [];

  const prev = byDay.get(days[days.length - 2]);
  const curr = byDay.get(days[days.length - 1]);
  if (!prev?.length || !curr?.length) return [];

  let H = -Infinity, L = Infinity, C = prev[prev.length - 1].close;
  for (const b of prev) {
    if (typeof b.high === "number" && b.high > H) H = b.high;
    if (typeof b.low === "number" && b.low < L) L = b.low;
  }
  if (!isFinite(H) || !isFinite(L) || !isFinite(C)) return [];

  // Standard / Traditional Floor Pivot formulas
  const P  = (H + L + C) / 3;
  const R1 = 2 * P - L;
  const S1 = 2 * P - H;
  const R2 = P + (H - L);
  const S2 = P - (H - L);
  const R3 = H + 2 * (P - L);
  const S3 = L - 2 * (H - P);

  const t0 = curr[0].time;
  const t1 = curr[curr.length - 1].time;

  return [
    { key: "R3", value: Number(R3.toFixed(2)), color: "rgba(248,113,113,0.90)", lineWidth: 1, lineStyle: 2, t0, t1 },
    { key: "R2", value: Number(R2.toFixed(2)), color: "rgba(248,113,113,0.75)", lineWidth: 1, lineStyle: 2, t0, t1 },
    { key: "R1", value: Number(R1.toFixed(2)), color: "rgba(251,146,60,0.90)",  lineWidth: 1, lineStyle: 2, t0, t1 },
    { key: "P",  value: Number(P.toFixed(2)),  color: "rgba(250,204,21,0.95)",  lineWidth: 2, lineStyle: 0, t0, t1 },
    { key: "S1", value: Number(S1.toFixed(2)), color: "rgba(56,189,248,0.90)",  lineWidth: 1, lineStyle: 2, t0, t1 },
    { key: "S2", value: Number(S2.toFixed(2)), color: "rgba(52,211,153,0.75)",  lineWidth: 1, lineStyle: 2, t0, t1 },
    { key: "S3", value: Number(S3.toFixed(2)), color: "rgba(52,211,153,0.90)",  lineWidth: 1, lineStyle: 2, t0, t1 },
  ];
}

function calcSupertrend(bars, period = 10, multiplier = 2) {
  if (!Array.isArray(bars) || bars.length < period + 1) return [];
  const tr = [];
  for (let i = 0; i < bars.length; i++) {
    const b = bars[i];
    if (i === 0) {
      tr.push(b.high - b.low);
    } else {
      const pc = bars[i - 1].close;
      tr.push(Math.max(b.high - b.low, Math.abs(b.high - pc), Math.abs(b.low - pc)));
    }
  }
  const atr = new Array(bars.length).fill(NaN);
  let sum = 0;
  for (let i = 0; i < period; i++) sum += tr[i];
  atr[period - 1] = sum / period;
  for (let i = period; i < bars.length; i++) {
    atr[i] = (atr[i - 1] * (period - 1) + tr[i]) / period;
  }

  const finalUpper = new Array(bars.length).fill(NaN);
  const finalLower = new Array(bars.length).fill(NaN);
  const trend = new Array(bars.length).fill(1);
  const line = [];

  for (let i = period - 1; i < bars.length; i++) {
    const hl2 = (bars[i].high + bars[i].low) / 2;
    const bu = hl2 + multiplier * atr[i];
    const bl = hl2 - multiplier * atr[i];

    if (i === period - 1) {
      finalUpper[i] = bu;
      finalLower[i] = bl;
      trend[i] = 1;
    } else {
      finalUpper[i] = (bu < finalUpper[i - 1] || bars[i - 1].close > finalUpper[i - 1]) ? bu : finalUpper[i - 1];
      finalLower[i] = (bl > finalLower[i - 1] || bars[i - 1].close < finalLower[i - 1]) ? bl : finalLower[i - 1];
      if (trend[i - 1] === 1) {
        trend[i] = bars[i].close < finalLower[i] ? -1 : 1;
      } else {
        trend[i] = bars[i].close > finalUpper[i] ? 1 : -1;
      }
    }

    const isUp = trend[i] === 1;
    line.push({
      time: bars[i].time,
      value: Number((isUp ? finalLower[i] : finalUpper[i]).toFixed(2)),
      color: isUp ? "#10B981" : "#EF4444",
    });
  }
  return line;
}

function OiBiasBadge({ ocData, loading }) {
  const rows = (ocData && ocData.rows) || [];
  if (loading && !rows.length) return null;
  if (!rows.length) return null;

  const ceList = rows
    .map((r) => ({ strike: r.strike, chg: Number(r.ce?.oi_change || 0) }))
    .sort((a, b) => Math.abs(b.chg) - Math.abs(a.chg))
    .slice(0, 5);
  const peList = rows
    .map((r) => ({ strike: r.strike, chg: Number(r.pe?.oi_change || 0) }))
    .sort((a, b) => Math.abs(b.chg) - Math.abs(a.chg))
    .slice(0, 5);

  const ceSum = ceList.reduce((acc, x) => acc + x.chg, 0);
  const peSum = peList.reduce((acc, x) => acc + x.chg, 0);
  const ratio = ceSum > 0 ? peSum / ceSum : peSum > 0 ? 9.99 : 1.0;

  let side = "WAIT";
  let badge = "bg-slate-800 text-slate-300 border-slate-700";
  let plainAction = "Mixed positioning. Wait for a clear breakout before taking a trade.";
  let avoidText = "Avoid chasing either side";
  if (ratio <= 0.7 && ceSum > 0) {
    side = "BEARISH · BUY PE";
    badge = "bg-rose-500/20 text-rose-300 border-rose-500/40";
    plainAction = "Big sellers are blocking upside. Look for Downward (PE) trades on bounces.";
    avoidText = "Avoid buying CE";
  } else if (ratio >= 1.3 && peSum > 0) {
    side = "BULLISH · BUY CE";
    badge = "bg-emerald-500/20 text-emerald-300 border-emerald-500/40";
    plainAction = "Big sellers are supporting downside. Look for Upward (CE) trades on dips.";
    avoidText = "Avoid buying PE";
  }

  return (
    <div className={`rounded-xl border px-2.5 py-2 ${badge}`}>
      <div className="text-[11px] font-extrabold tracking-wide">{side}</div>
      <div className="text-[10px] mt-0.5 leading-snug opacity-95">{plainAction}</div>
      <div className="text-[10px] mt-0.5 font-semibold underline underline-offset-2">{avoidText}</div>
    </div>
  );
}

function Top5OiSignal({ symbol, ocData, loading }) {
  const rows = (ocData && ocData.rows) || [];
  const fmtL = (v) => {
    const abs = Math.abs(v);
    const sign = v < 0 ? "-" : "";
    if (abs >= 1e7) return `${sign}${(abs / 1e7).toFixed(2)}Cr`;
    if (abs >= 1e5) return `${sign}${(abs / 1e5).toFixed(2)}L`;
    if (abs >= 1e3) return `${sign}${(abs / 1e3).toFixed(1)}K`;
    return `${sign}${Math.round(abs)}`;
  };

  if (loading && !rows.length) {
    return (
      <div className="rounded-xl border border-slate-800 bg-[#0C1422] p-2 text-xs text-slate-200">
        Loading OI signal…
      </div>
    );
  }

  if (!rows.length) {
    return (
      <div className="rounded-xl border border-slate-800 bg-[#0C1422] p-2">
        <div className="text-[11.5px] leading-snug font-bold tracking-wider text-slate-200 mb-1">TOP 5 OI CHANGE SIGNAL</div>
        <div className="text-[12.5px] text-slate-300">Select an Indian index (NIFTY, BANKNIFTY, SENSEX) to view live OI writing bias.</div>
      </div>
    );
  }

  const ceList = rows
    .map((r) => ({ strike: r.strike, chg: Number(r.ce?.oi_change || 0) }))
    .sort((a, b) => Math.abs(b.chg) - Math.abs(a.chg))
    .slice(0, 5);

  const peList = rows
    .map((r) => ({ strike: r.strike, chg: Number(r.pe?.oi_change || 0) }))
    .sort((a, b) => Math.abs(b.chg) - Math.abs(a.chg))
    .slice(0, 5);

  const ceSum = ceList.reduce((acc, x) => acc + x.chg, 0);
  const peSum = peList.reduce((acc, x) => acc + x.chg, 0);
  const ratio = ceSum > 0 ? peSum / ceSum : peSum > 0 ? 9.99 : 1.0;

  let side = "WAIT";
  let badge = "bg-slate-800 text-slate-300 border-slate-700";
  let plainAction = "Mixed positioning. Wait for a clear breakout before taking a trade.";
  let avoidText = "Avoid chasing either side";
  if (ratio <= 0.7 && ceSum > 0) {
    side = "BEARISH · BUY PE";
    badge = "bg-rose-500/20 text-rose-300 border-rose-500/40";
    plainAction = "Big sellers are blocking upside. Look for Downward (PE) trades on bounces.";
    avoidText = "Avoid buying CE";
  } else if (ratio >= 1.3 && peSum > 0) {
    side = "BULLISH · BUY CE";
    badge = "bg-emerald-500/20 text-emerald-300 border-emerald-500/40";
    plainAction = "Big sellers are supporting downside. Look for Upward (CE) trades on dips.";
    avoidText = "Avoid buying PE";
  }

  const resistance = [...ceList].filter((x) => x.chg > 0).sort((a, b) => b.chg - a.chg)[0];
  const support = [...peList].filter((x) => x.chg > 0).sort((a, b) => b.chg - a.chg)[0];

  const totalAbs = Math.abs(ceSum) + Math.abs(peSum) || 1;
  const peWidth = Math.max(4, Math.min(96, (Math.max(0, peSum) / totalAbs) * 100));

  return (
    <div className="rounded-xl border border-slate-800 bg-[#0C1422] p-2 space-y-2.5">
      <div className="flex items-center justify-between">
        <div className="text-[11.5px] leading-snug font-bold tracking-wider text-slate-200">TOP 5 OI CHANGE SIGNAL</div>
        <span className="text-[11.5px] leading-snug font-mono tabular-nums tracking-tight text-slate-200">{symbol}</span>
      </div>

      <div className="grid grid-cols-2 gap-1.5 text-[11.5px] leading-snug">
        <div className="rounded-md bg-rose-950/30 border border-rose-500/20 px-2 py-1.5">
          <div className="text-rose-300/80 text-[10.5px] tracking-wide uppercase">Ceiling (Resist)</div>
          <div className="font-mono tabular-nums tracking-tight font-bold text-rose-200">{resistance ? resistance.strike : "—"}</div>
        </div>
        <div className="rounded-md bg-emerald-950/30 border border-emerald-500/20 px-2 py-1.5">
          <div className="text-emerald-300/80 text-[10.5px] tracking-wide uppercase">Floor (Support)</div>
          <div className="font-mono tabular-nums tracking-tight font-bold text-emerald-200">{support ? support.strike : "—"}</div>
        </div>
      </div>

      <div>
        <div className="flex justify-between text-[10.5px] tracking-wide font-mono tabular-nums tracking-tight text-slate-200 mb-1">
          <span>PE ΔOI: <strong className="text-emerald-300">{fmtL(peSum)}</strong></span>
          <span>Ratio: <strong className="text-white">{ratio.toFixed(2)}</strong></span>
          <span>CE ΔOI: <strong className="text-rose-300">{fmtL(ceSum)}</strong></span>
        </div>
        <div className="h-1.5 w-full rounded-full bg-rose-500/40 overflow-hidden">
          <div className="h-full bg-emerald-400" style={{ width: `${peWidth}%` }} />
        </div>
        <div className="text-[10.5px] tracking-wide text-slate-300 mt-1">
          Below 0.7 = Bearish · Above 1.3 = Bullish
        </div>
      </div>

      <div className="grid grid-cols-2 gap-2 pt-1 border-t border-slate-800/80">
        <div>
          <div className="text-[10.5px] tracking-wide font-bold text-rose-300 mb-1">TOP 5 CE · RESIST</div>
          <div className="space-y-0.5 text-[11.5px] leading-snug font-mono tabular-nums tracking-tight">
            {ceList.map((x) => (
              <div key={`ce-${x.strike}`} className="flex justify-between items-center">
                <span className="text-slate-300">{x.strike}</span>
                <span className={x.chg < 0 ? "text-amber-300" : "text-rose-300"}>
                  {fmtL(x.chg)}{x.chg < 0 ? " EXIT" : ""}
                </span>
              </div>
            ))}
          </div>
        </div>
        <div>
          <div className="text-[10.5px] tracking-wide font-bold text-emerald-300 mb-1">TOP 5 PE · SUPPORT</div>
          <div className="space-y-0.5 text-[11.5px] leading-snug font-mono tabular-nums tracking-tight">
            {peList.map((x) => (
              <div key={`pe-${x.strike}`} className="flex justify-between items-center">
                <span className="text-slate-300">{x.strike}</span>
                <span className={x.chg < 0 ? "text-amber-300" : "text-emerald-300"}>
                  {fmtL(x.chg)}{x.chg < 0 ? " EXIT" : ""}
                </span>
              </div>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
}

function SentimentGauge({ symbol, sentiment, loading }) {
  const score = sentiment && typeof sentiment.score === "number"
    ? Math.max(0, Math.min(100, sentiment.score))
    : null;

  let zone = "AWAITING DATA";
  let zoneColor = "#64748B";
  if (score !== null) {
    if (score >= 80) {
      zone = "EXTREME BULLISH";
      zoneColor = "#10B981";
    } else if (score >= 60) {
      zone = "BULLISH";
      zoneColor = "#34D399";
    } else if (score >= 40) {
      zone = "NEUTRAL";
      zoneColor = "#FACC15";
    } else if (score >= 20) {
      zone = "BEARISH";
      zoneColor = "#FB923C";
    } else {
      zone = "EXTREME BEARISH";
      zoneColor = "#EF4444";
    }
  }

  // Needle angle: -90deg (left, 0) to +90deg (right, 100)
  const angle = score === null ? 0 : (score / 100) * 180 - 90;

  return (
    <div className="rounded-xl border border-slate-800 bg-[#0C1422] p-2">
      <div className="flex items-center justify-between mb-1">
        <span className="text-[10px] font-bold tracking-wider text-slate-400">
          SENTIMENT GAUGE
        </span>
        <span className="text-[10px] font-mono text-sky-300">{symbol}</span>
      </div>

      <div className="relative flex flex-col items-center">
        <svg viewBox="0 0 200 112" className="w-full max-w-[210px] h-auto overflow-visible">
          {/* 5 Color Arcs: Extreme Bearish -> Bearish -> Neutral -> Bullish -> Extreme Bullish */}
          <path d="M 20 100 A 80 80 0 0 1 35.28 52.98" fill="none" stroke="#EF4444" strokeWidth="14" strokeLinecap="butt" />
          <path d="M 35.28 52.98 A 80 80 0 0 1 75.28 23.92" fill="none" stroke="#FB923C" strokeWidth="14" strokeLinecap="butt" />
          <path d="M 75.28 23.92 A 80 80 0 0 1 124.72 23.92" fill="none" stroke="#FACC15" strokeWidth="14" strokeLinecap="butt" />
          <path d="M 124.72 23.92 A 80 80 0 0 1 164.72 52.98" fill="none" stroke="#34D399" strokeWidth="14" strokeLinecap="butt" />
          <path d="M 164.72 52.98 A 80 80 0 0 1 180 100" fill="none" stroke="#10B981" strokeWidth="14" strokeLinecap="butt" />

          {/* Needle */}
          <g transform={`translate(100, 100) rotate(${angle})`} style={{ transition: "transform 0.45s ease-out" }}>
            <line x1="0" y1="0" x2="0" y2="-68" stroke="#F8FAFC" strokeWidth="3" strokeLinecap="round" />
            <circle cx="0" cy="0" r="5" fill="#F8FAFC" />
          </g>
        </svg>

        <div className="flex items-center justify-between w-full text-[8px] font-mono text-slate-500 -mt-1 px-1">
          <span>EXT BEAR</span>
          <span>NEUTRAL</span>
          <span>EXT BULL</span>
        </div>

        <div className="mt-2 text-center">
          <div className="text-xl font-mono font-extrabold text-white">
            {loading ? "…" : score !== null ? score.toFixed(1) : "—"}
          </div>
          <div className="text-[10px] font-bold tracking-wide mt-0.5" style={{ color: zoneColor }}>
            {loading ? "Updating…" : zone}
          </div>
        </div>
      </div>
    </div>
  );
}

function CandlePanel({ symbol, interval, setIntervalVal }) {
  const containerRef = useRef(null);
  const panelRef = useRef(null);
  const chartRef = useRef(null);
  const seriesRef = useRef(null);
  const stRef = useRef(null);
  const pivotRefs = useRef([]);
  const [isFs, setIsFs] = useState(false);
  const [state, setState] = useState({ loading: true, error: "", source: "", sentiment: null, count: 0 });

  useEffect(() => {
    const onKey = (e) => { if (e.key === "Escape") setIsFs(false); };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  useEffect(() => {
    if (!chartRef.current || !containerRef.current) return;
    const resize = () => {
      const h = isFs ? Math.max(360, window.innerHeight - 105) : Math.max(300, Math.min(460, Math.round(window.innerHeight - 360)));
      containerRef.current.style.height = h + "px";
      chartRef.current.applyOptions({ width: containerRef.current.clientWidth || 600, height: h });
      chartRef.current?.timeScale().fitContent();
    };
    const t = setTimeout(resize, 60);
    return () => clearTimeout(t);
  }, [isFs]);

  useEffect(() => {
    const el = containerRef.current;
    if (!el || !window.LightweightCharts) return;
    const fmtIST = (time, withDate) => {
      if (time == null) return "";
      const d = typeof time === "number"
        ? new Date(time < 1e12 ? time * 1000 : time)
        : (time.year ? new Date(Date.UTC(time.year, time.month - 1, time.day)) : new Date(time));
      if (Number.isNaN(d.getTime())) return String(time);
      const opts = {
        timeZone: "Asia/Kolkata",
        hour: "2-digit",
        minute: "2-digit",
        hour12: false,
      };
      if (withDate) {
        opts.day = "2-digit";
        opts.month = "short";
      }
      return new Intl.DateTimeFormat("en-IN", opts).format(d) + (withDate ? " IST" : "");
    };
    const chart = window.LightweightCharts.createChart(el, {
      height: Math.max(300, Math.min(460, Math.round(window.innerHeight - 360))),
      layout: { background: { color: "#080E18" }, textColor: "#94A3B8" },
      grid: { vertLines: { color: "#131D2E" }, horzLines: { color: "#131D2E" } },
      rightPriceScale: { borderColor: "#1E293B", scaleMargins: { top: 0.03, bottom: 0.03 } },
      localization: {
        timeFormatter: (t) => fmtIST(t, true),
      },
      timeScale: {
        barSpacing: 11,
        rightOffset: 4,
        borderColor: "#1E293B",
        timeVisible: true,
        secondsVisible: false,
        tickMarkFormatter: (t) => fmtIST(t, false),
      },
    });
    if (window.__geAttachAxisZoom) window.__geAttachAxisZoom(el, chart);
    const series = chart.addCandlestickSeries({
      upColor: "#10B981",
      downColor: "#EF4444",
      borderVisible: false,
      wickUpColor: "#10B981",
      wickDownColor: "#EF4444",
    });
    const stLine = chart.addLineSeries({
      color: "#10B981",
      lineWidth: 2,
      priceLineVisible: false,
      lastValueVisible: true,
      crosshairMarkerVisible: false,
      title: "ST(10,2)",
    });
    chartRef.current = chart;
    seriesRef.current = series;
    stRef.current = stLine;
    const ro = new ResizeObserver(() => {
      if (containerRef.current && chartRef.current) {
        chartRef.current.applyOptions({ width: containerRef.current.clientWidth });
      }
    });
    ro.observe(el);
    return () => { ro.disconnect(); chart.remove(); chartRef.current = null; seriesRef.current = null; };
  }, []);

  useEffect(() => {
    let alive = true;
    async function load() {
      setState((s) => ({ ...s, loading: true, error: "" }));
      try {
        const res = await fetch(`/api/candles?symbol=${encodeURIComponent(symbol)}&interval=${encodeURIComponent(interval)}`);
        const json = await res.json();
        if (!alive) return;
        if (json.status !== "ok" || !Array.isArray(json.candles) || !json.candles.length) {
          setState({ loading: false, error: json.detail || "No candle bars returned", source: "", sentiment: null, count: 0 });
          return;
        }
        const formatted = json.candles
          .map((c) => {
            let t = c.time;
            if (typeof t === "string") {
              const p = Date.parse(t);
              if (!Number.isNaN(p)) t = Math.floor(p / 1000);
            }
            return { time: t, open: Number(c.open), high: Number(c.high), low: Number(c.low), close: Number(c.close) };
          })
          .filter((c) => Number.isFinite(c.open) && Number.isFinite(c.close));
        if (seriesRef.current) {
          seriesRef.current.setData(formatted);
          try {
            const _st = calcSupertrend(formatted, 10, 2);
            if (stRef.current) stRef.current.setData(_st);
            if (seriesRef.current) {
              for (const pl of pivotRefs.current) {
                try { seriesRef.current.removePriceLine(pl); } catch (_) {}
              }
              pivotRefs.current = [];
              const _pivs = calcStandardPivots(formatted);
              for (const pv of _pivs) {
                const pl = seriesRef.current.createPriceLine({
                  price: pv.value,
                  color: pv.color,
                  lineWidth: pv.lineWidth,
                  lineStyle: pv.lineStyle,
                  axisLabelVisible: true,
                  title: pv.key,
                });
                pivotRefs.current.push(pl);
              }
            }
          } catch (_) {}
          const _ts = chartRef.current?.timeScale();
          const _n = formatted.length;
          if (_ts) {
            if (_n > 75) _ts.setVisibleLogicalRange({ from: _n - 75, to: _n + 4 });
            else _ts.fitContent();
          }
        }
        setState({ loading: false, error: "", source: json.source || "", sentiment: json.sentiment || null, count: formatted.length });
      } catch (e) {
        if (alive) setState({ loading: false, error: String(e), source: "", sentiment: null, count: 0 });
      }
    }
    load();
    return () => { alive = false; };
  }, [symbol, interval]);

  const comps = state.sentiment?.components || {};

  return (
    <div ref={panelRef} className={isFs ? "fixed inset-0 z-[99999] bg-[#0B1120] p-4 flex flex-col overflow-hidden" : "mt-3 rounded-xl border border-slate-800 bg-[#0C1422] p-2"}>
      <div className="flex flex-wrap items-center justify-between gap-2 mb-2">
        <div className="flex items-center gap-2">
          <span className="text-xs font-bold text-slate-100">{symbol}</span>
          <span className="text-[10px] font-mono text-slate-400">
            {state.source ? `${state.source} · ${state.count} bars` : "Awaiting candles"}
          </span>
        </div>
        <div className="flex items-center gap-1.5">
          {["5minute", "15minute", "60minute", "day"].map((iv) => (
            <button
              key={iv}
              onClick={() => setIntervalVal(iv)}
              className={`px-2 py-0.5 rounded text-[10px] font-mono border ${
                interval === iv ? "border-sky-400 bg-sky-500/20 text-sky-200" : "border-slate-800 bg-slate-900 text-slate-400"
              }`}
            >
              {iv}
            </button>
          ))}
          {state.sentiment && (
            <span className="ml-2 px-2 py-0.5 rounded bg-slate-800 text-[10px] font-mono text-sky-300">
              {state.sentiment.score} · {state.sentiment.label}
            </span>
          )}
          <button
            type="button"
            onClick={() => setIsFs((v) => !v)}
            title={isFs ? "Exit Fullscreen (Esc)" : "Fullscreen Chart"}
            className={
              isFs
                ? "ml-2 px-3 py-1 rounded text-[11px] font-bold border border-rose-400 bg-rose-600/90 text-white hover:bg-rose-500 cursor-pointer"
                : "ml-2 px-2 py-0.5 rounded text-[10px] font-bold border border-slate-700 bg-slate-900 text-slate-200 hover:bg-slate-800 cursor-pointer"
            }
          >
            {isFs ? "✕ Exit Fullscreen (Esc)" : "⛶ Fullscreen"}
          </button>
        </div>
      </div>
      {state.error ? (
        <div className="h-[240px] flex items-center justify-center text-xs text-amber-300 border border-dashed border-slate-800 rounded">
          {state.error}
        </div>
      ) : (
        <div ref={containerRef} className="w-full min-h-[240px]" />
      )}
      {Object.keys(comps).length > 0 && (
        <div className="grid grid-cols-4 sm:grid-cols-8 gap-1.5 mt-2 pt-2 border-t border-slate-800/80 text-[10px]">
          {Object.entries(comps).map(([k, v]) => (
            <div key={k} className="rounded bg-slate-900/80 px-2 py-1 border border-slate-800 flex justify-between">
              <span className="text-slate-400">{k}</span>
              <span className="font-mono text-slate-100">{typeof v === "number" ? v.toFixed(1) : "—"}</span>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

function OptionsTab() {
  const [index, setIndex] = useState("NIFTY");
  const [optionType, setOptionType] = useState("CE");
  const [expiries, setExpiries] = useState([]);
  const [expiry, setExpiry] = useState("");
  const [chain, setChain] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    let alive = true;
    async function loadExp() {
      setError("");
      try {
        const r = await fetch(`/api/expiries?index=${encodeURIComponent(index)}`);
        const d = await r.json();
        if (!alive) return;
        if (!r.ok) {
          setExpiries([]);
          setExpiry("");
          setError(d.detail || `Expiries HTTP ${r.status}`);
          return;
        }
        const list = d.expiries || [];
        setExpiries(list);
        setExpiry(d.defaultExpiry || (list[0]?.date ?? ""));
      } catch (e) {
        if (alive) setError(String(e));
      }
    }
    loadExp();
    return () => { alive = false; };
  }, [index]);

  useEffect(() => {
    let alive = true;
    async function loadChain() {
      setLoading(true);
      setError("");
      try {
        const q = new URLSearchParams({ index, option_type: optionType });
        if (expiry) q.set("expiry", expiry);
        const r = await fetch(`/api/option-chain?${q.toString()}`);
        const d = await r.json();
        if (!alive) return;
        if (!r.ok) {
          setChain(null);
          setError(d.detail || `Option chain HTTP ${r.status}`);
        } else {
          setChain(d);
        }
      } catch (e) {
        if (alive) setError(String(e));
      } finally {
        if (alive) setLoading(false);
      }
    }
    loadChain();
    return () => { alive = false; };
  }, [index, expiry, optionType]);

  const rows = chain?.rows || [];

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-slate-800 bg-[#0C1422] p-2">
        <div className="flex flex-wrap items-center gap-2">
          {["NIFTY", "BANKNIFTY", "SENSEX"].map((idx) => (
            <button
              key={idx}
              onClick={() => setIndex(idx)}
              className={`px-3 py-1 rounded text-xs font-bold border ${
                index === idx ? "bg-sky-500/20 border-sky-400 text-sky-200" : "bg-slate-900 border-slate-800 text-slate-400"
              }`}
            >
              {idx}
            </button>
          ))}
          <select
            value={expiry}
            onChange={(e) => setExpiry(e.target.value)}
            className="rounded bg-slate-900 border border-slate-700 px-2.5 py-1 text-xs text-slate-100"
          >
            {expiries.length ? expiries.map((exp) => <option key={exp.date} value={exp.date}>{exp.label}</option>) : <option value="">Default Expiry</option>}
          </select>
          {["CE", "PE"].map((side) => (
            <button
              key={side}
              onClick={() => setOptionType(side)}
              className={`px-2.5 py-1 rounded text-xs font-mono border ${
                optionType === side ? "bg-emerald-500/20 border-emerald-400 text-emerald-200" : "bg-slate-900 border-slate-800 text-slate-400"
              }`}
            >
              {side}
            </button>
          ))}
        </div>
        <div className="text-xs font-mono text-slate-300">
          Spot: <b className="text-white">{fmtNum(chain?.spot)}</b> · ATM: <b className="text-sky-300">{fmtNum(chain?.atmStrike, 0)}</b>
        </div>
      </div>

      {error && (
        <div className="rounded-lg border border-amber-500/40 bg-amber-950/30 px-3 py-2 text-xs text-amber-200 break-all">
          {error}
        </div>
      )}

      <div className="overflow-x-auto rounded-xl border border-slate-800 bg-[#0C1422]">
        <table className="w-full text-xs">
          <thead className="bg-slate-900 text-slate-400 border-b border-slate-800">
            <tr>
              <th className="px-3 py-2 text-left">CE LTP</th>
              <th className="px-3 py-2 text-left">CE Intrinsic</th>
              <th className="px-3 py-2 text-left">CE TV</th>
              <th className="px-3 py-2 text-left">CE</th>
              <th className="px-3 py-2 text-center text-white">Strike</th>
              <th className="px-3 py-2 text-right">PE</th>
              <th className="px-3 py-2 text-right">PE TV</th>
              <th className="px-3 py-2 text-right">PE Intrinsic</th>
              <th className="px-3 py-2 text-right">PE LTP</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-800/70 font-mono">
            {loading ? (
              <tr><td colSpan={9} className="px-4 py-8 text-center text-slate-400">Loading option chain...</td></tr>
            ) : !rows.length ? (
              <tr><td colSpan={9} className="px-4 py-8 text-center text-slate-400">No option strikes returned. Refresh UPSTOX_ACCESS_TOKEN in .env.</td></tr>
            ) : (
              rows.map((r) => (
                <tr key={r.strike} data-strike={r.strike} data-oc-underlying={index} data-atm={r.is_atm ? "1" : "0"} className={r.is_atm ? "bg-sky-500/10 font-semibold" : "hover:bg-slate-900/50"}>
                  {(() => {
                    const openLeg = (e, side, leg) => {
                      e.preventDefault();
                      e.stopPropagation();
                      if (e.nativeEvent && typeof e.nativeEvent.stopImmediatePropagation === "function") {
                        e.nativeEvent.stopImmediatePropagation();
                      }
                      const key = leg && leg.instrument_key ? leg.instrument_key : "";
                      const strikeTxt = String(r.strike).replace(/\.0+$/, "");
                      if (!key) {
                        alert(`Exact option contract key is unavailable for ${index} ${strikeTxt} ${side}. Please refresh the option chain.`);
                        return;
                      }
                      const navKeys = rows
                        .map((rowItem) => (side === "PE" ? rowItem.pe?.instrument_key : rowItem.ce?.instrument_key))
                        .filter(Boolean);
                      const fullLabel = `${index} ${strikeTxt} ${side}`;
                      console.log("[GE-OC-DIRECT]", key, fullLabel);
                      if (typeof window.openStockChartModal === "function") {
                        window.openStockChartModal(key, fullLabel, navKeys.length ? navKeys : [key]);
                      }
                    };
                    const atmSide = optionType === "PE" ? "PE" : "CE";
                    const atmLeg = atmSide === "PE" ? r.pe : r.ce;
                    return (
                      <>
                        <td data-side="CE" data-instrument-key={r.ce?.instrument_key || ""} onClick={(e) => openLeg(e, "CE", r.ce)} className="px-3 py-2 text-emerald-300 cursor-pointer hover:underline">{fmtNum(r.ce?.ltp)}</td>
                        <td data-side="CE" data-instrument-key={r.ce?.instrument_key || ""} onClick={(e) => openLeg(e, "CE", r.ce)} className="px-3 py-2 text-slate-300 cursor-pointer">{fmtNum(r.ce?.intrinsic)}</td>
                        <td data-side="CE" data-instrument-key={r.ce?.instrument_key || ""} onClick={(e) => openLeg(e, "CE", r.ce)} className="px-3 py-2 text-slate-400 cursor-pointer">{fmtNum(r.ce?.tv)}</td>
                        <td data-side="CE" data-instrument-key={r.ce?.instrument_key || ""} onClick={(e) => openLeg(e, "CE", r.ce)} className="px-3 py-2 text-slate-400 cursor-pointer">{r.ce?.state}</td>
                        <td data-side={atmSide} data-instrument-key={atmLeg?.instrument_key || ""} onClick={(e) => openLeg(e, atmSide, atmLeg)} className="px-3 py-2 text-center text-white cursor-pointer hover:underline">{fmtNum(r.strike, 0)}{r.is_atm ? " · ATM" : ""}</td>
                        <td data-side="PE" data-instrument-key={r.pe?.instrument_key || ""} onClick={(e) => openLeg(e, "PE", r.pe)} className="px-3 py-2 text-right text-slate-400 cursor-pointer">{r.pe?.state}</td>
                        <td data-side="PE" data-instrument-key={r.pe?.instrument_key || ""} onClick={(e) => openLeg(e, "PE", r.pe)} className="px-3 py-2 text-right text-slate-400 cursor-pointer">{fmtNum(r.pe?.tv)}</td>
                        <td data-side="PE" data-instrument-key={r.pe?.instrument_key || ""} onClick={(e) => openLeg(e, "PE", r.pe)} className="px-3 py-2 text-right text-slate-300 cursor-pointer">{fmtNum(r.pe?.intrinsic)}</td>
                        <td data-side="PE" data-instrument-key={r.pe?.instrument_key || ""} onClick={(e) => openLeg(e, "PE", r.pe)} className="px-3 py-2 text-right text-rose-300 cursor-pointer hover:underline">{fmtNum(r.pe?.ltp)}</td>
                      </>
                    );
                  })()}
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
}

function DashboardTop5Movers() {
  const [data, setData] = useState({ bullish: [], bearish: [], updated_at: "", scan_hhmm: "—" });

  const getIstNow = () => new Date(new Date().toLocaleString("en-US", { timeZone: "Asia/Kolkata" }));
  const getIstDateKey = (d) =>
    `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
  const fmtIstHHMM = (d) =>
    `${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`;
  const getScanSlot = (d) => {
    const elapsed = (d.getHours() * 60 + d.getMinutes()) - (9 * 60 + 15);
    if (elapsed < 5) return -1;
    if (elapsed < 15) return 0;
    if (elapsed < 60) return 1;
    return Math.floor(elapsed / 60) + 1;
  };

  const STORAGE_KEY = "ge_fno_power_scanner_v3";
  const loadSessionStore = () => {
    const dayKey = getIstDateKey(getIstNow());
    try {
      const raw = JSON.parse(localStorage.getItem(STORAGE_KEY) || "null");
      if (raw && raw.dayKey === dayKey) return raw;
    } catch (_) {}
    return { dayKey, seen: {} };
  };
  const saveSessionStore = (store) => {
    try { localStorage.setItem(STORAGE_KEY, JSON.stringify(store)); } catch (_) {}
  };

  const clamp = (x, lo, hi) => Math.max(lo, Math.min(hi, x));

  const computePower = (r, prevEntry, slot) => {
    const pct = Number(r.pct_change) || 0;
    const ltp = Number(r.ltp) || 0;
    const vwap = Number(r.vwap || 0);
    const vp = vwap > 0 ? ((ltp - vwap) / vwap) * 100 : null;
    const high = Number(r.high || 0);
    const low = Number(r.low || 0);
    const pos = high > low ? (ltp - low) / (high - low) : (pct >= 0 ? 0.75 : 0.25);
    const refPx = prevEntry?.refPx || ltp;
    const mom = refPx > 0 ? ((ltp - refPx) / refPx) * 100 : pct * 0.4;
    const rvol = r.rvol != null && Number.isFinite(Number(r.rvol)) ? Number(r.rvol) : null;

    const rawScore =
      clamp(pct / 1.5, -1, 1) * 35 +
      clamp((vp != null ? vp : pct * 0.5) / 0.8, -1, 1) * 25 +
      (pos - 0.5) * 2 * 20 +
      clamp(mom / 0.8, -1, 1) * 20;
    const mult = rvol != null ? clamp(rvol / 1.5, 0.6, 1.4) : 1.0;
    const score = Math.round(clamp(rawScore * mult, -100, 100));

    const prevScore = prevEntry?.lastScore;
    const revUp = (prevScore != null && prevScore <= -20 && score > 0) || (pct < -0.3 && mom > 0.3 && ((vp != null && vp > 0) || score > -20));
    const revDn = (prevScore != null && prevScore >= 20 && score < 0) || (pct > 0.3 && mom < -0.3 && ((vp != null && vp < 0) || score < 20));

    let cls = "NEUTRAL";
    if (slot === 0) {
      cls = pct >= 0.5 ? "GAP UP" : pct <= -0.5 ? "GAP DOWN" : "NEUTRAL";
    } else if (revUp) {
      cls = "REVERSAL UP";
    } else if (revDn) {
      cls = "REVERSAL DOWN";
    } else if (score >= 70 && (rvol == null || rvol >= 2.0)) {
      cls = "EXTREME BULL";
    } else if (score <= -70 && (rvol == null || rvol >= 2.0)) {
      cls = "EXTREME BEAR";
    } else if (score >= 35) {
      cls = "BULLISH";
    } else if (score <= -35) {
      cls = "BEARISH";
    } else if (score >= 10) {
      cls = "MILD BULL";
    } else if (score <= -10) {
      cls = "MILD BEAR";
    }

    const ICONS = {
      "EXTREME BULL": "⇑", "EXTREME BEAR": "⇓",
      "BULLISH": "▲", "BEARISH": "▼",
      "MILD BULL": "△", "MILD BEAR": "▽",
      "REVERSAL UP": "↗", "REVERSAL DOWN": "↘",
      "GAP UP": "⇡", "GAP DOWN": "⇣",
      "NEUTRAL": "•",
    };
    return { score, cls, icon: ICONS[cls] || "•" };
  };

  const badgeStyle = (cls) => {
    switch (cls) {
      case "EXTREME BULL": return "bg-emerald-600 text-white font-bold";
      case "BULLISH": return "bg-emerald-600/50 text-emerald-100";
      case "MILD BULL": return "bg-emerald-900/50 text-emerald-300";
      case "EXTREME BEAR": return "bg-red-600 text-white font-bold border border-red-400";
      case "BEARISH": return "bg-red-600 text-white font-semibold";
      case "MILD BEAR": return "bg-red-700 text-white font-semibold";
      case "REVERSAL UP": return "bg-sky-500 text-white font-bold";
      case "REVERSAL DOWN": return "bg-orange-500 text-white font-bold";
      case "GAP UP": return "bg-teal-600/70 text-white";
      case "GAP DOWN": return "bg-red-700 text-white font-semibold";
      default: return "bg-slate-800 text-slate-300";
    }
  };

  useEffect(() => {
    let alive = true;
    async function fetchTop5() {
      try {
        const r = await fetch("/api/fno-movers?refresh=0");
        const j = await r.json();
        if (!alive || !j) return;

        const ist = getIstNow();
        const nowHHMM = fmtIstHHMM(ist);
        const slot = getScanSlot(ist);
        const store = loadSessionStore();

        const enrich = (list) =>
          (list || []).slice(0, 5).map((item) => {
            const prev = store.seen[item.symbol];
            const pwr = computePower(item, prev, slot);
            if (!prev) {
              store.seen[item.symbol] = {
                firstSeen: nowHHMM,
                lastSlot: slot,
                lastScore: pwr.score,
                refPx: Number(item.ltp) || 0,
                trail: pwr.icon,
              };
            } else {
              if (slot > prev.lastSlot) {
                prev.lastSlot = slot;
                prev.trail = ((prev.trail || "") + pwr.icon).slice(-8);
                prev.refPx = Number(item.ltp) || prev.refPx;
              } else if (!prev.trail) {
                prev.trail = pwr.icon;
              }
              prev.lastScore = pwr.score;
            }
            const cur = store.seen[item.symbol];
            return {
              ...item,
              first_seen: cur.firstSeen,
              power_score: pwr.score,
              power_cls: pwr.cls,
              trail: cur.trail,
            };
          });

        const bullish = enrich(j.bullish);
        const bearish = enrich(j.bearish);
        saveSessionStore(store);
        setData({ bullish, bearish, updated_at: j.updated_at || "", scan_hhmm: nowHHMM });
      } catch (_) {}
    }
    fetchTop5();
    const id = setInterval(fetchTop5, 15000);
    return () => { alive = false; clearInterval(id); };
  }, []);

  const allNav = [...data.bullish, ...data.bearish].map((x) => x.symbol);

  const renderRow = (r, pos, idx) => (
    <tr
      key={`${pos ? "B" : "S"}-${r.symbol}`}
      onClick={() => {
        if (typeof window.openStockChartModal === "function") {
          window.openStockChartModal(r.symbol, pos ? "BULLISH" : "BEARISH", allNav);
        }
      }}
      className="hover:bg-slate-900/70 cursor-pointer"
    >
      <td className="px-2 py-0.5 text-slate-500 text-[10px] whitespace-nowrap">{idx}</td>
      <td className="px-1.5 py-0.5 font-sans font-semibold text-slate-100 whitespace-nowrap">{r.symbol}</td>
      <td className="px-2 py-0.5 text-right text-slate-200 whitespace-nowrap">{fmtNum(r.ltp)}</td>
      <td className={`px-2 py-0.5 text-right ${pos ? "text-emerald-400" : "text-rose-400"} whitespace-nowrap`}>{fmtPct(r.pct_change)}</td>
      <td className="px-2 py-0.5 text-right text-slate-100 whitespace-nowrap">{r.power_score ?? "—"}</td>
      <td className="px-2 py-0.5 text-center whitespace-nowrap">
        <span style={r.power_cls === "REVERSAL UP" ? { backgroundColor: "#06b6d4", color: "#020617" } : r.power_cls === "REVERSAL DOWN" ? { backgroundColor: "#f59e0b", color: "#020617" } : undefined} className={`inline-block px-1.5 py-0.5 rounded text-[10px] tracking-tight whitespace-nowrap ${badgeStyle(r.power_cls)}`}>
          {r.power_cls || "—"}
        </span>
      </td>
      <td className="px-2 py-0.5 text-center text-slate-200 tracking-wider whitespace-nowrap">{r.trail || "•"}</td>
      <td className="px-1.5 py-0.5 text-right text-sky-300 whitespace-nowrap">{r.first_seen || "—"}</td>
    </tr>
  );

  return (
    <div className="mt-2 rounded-xl border border-slate-800 bg-[#0C1422] overflow-hidden">
      <div className="px-3 py-1 border-b border-slate-800 flex items-center justify-between">
        <div className="flex items-center gap-2">
          <h3 className="text-[11px] font-bold tracking-wide text-slate-100">F&O POWER MOVERS · TOP 5 BULLISH / TOP 5 BEARISH</h3>
          <span className="px-1.5 py-0.5 rounded bg-sky-600/30 text-sky-300 font-mono text-[10px] font-bold">Scan {data.scan_hhmm}</span>
        </div>
        <span className="text-[10px] font-mono text-slate-400">Updated: {data.updated_at || "Live"}</span>
      </div>
      <div className="overflow-x-auto">
        <table className="w-full text-[11px] leading-tight">
          <thead className="bg-slate-900/80 text-slate-400 text-[10px]">
            <tr>
              <th className="px-2 py-0.5 text-left">#</th>
              <th className="px-1.5 py-0.5 text-left">Symbol</th>
              <th className="px-2 py-0.5 text-right">LTP</th>
              <th className="px-2 py-0.5 text-right">%</th>
              <th className="px-2 py-0.5 text-right">Score</th>
              <th className="px-2 py-0.5 text-center">Power</th>
              <th className="px-2 py-0.5 text-center">Trail</th>
              <th className="px-1.5 py-0.5 text-right">1st Seen</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-800/70 font-mono">
            {!data.bullish.length && !data.bearish.length ? (
              <tr><td colSpan={8} className="px-2 py-5 text-center text-slate-500">Loading F&O movers...</td></tr>
            ) : (
              <>
                {data.bullish.map((r, i) => renderRow(r, true, i + 1))}
                <tr className="bg-slate-800/80">
                  <td colSpan={8} className="px-2 py-0.5 text-[10px] font-sans font-bold tracking-wider text-rose-300">
                    ▼ TOP 5 BEARISH F&O
                  </td>
                </tr>
                {data.bearish.map((r, i) => renderRow(r, false, i + 6))}
              </>
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
}

function MoversTab() {
  const [payload, setPayload] = useState(null);
  const [loading, setLoading] = useState(false);

  // IST helpers (session resets fresh every day at 09:15 IST)
  const getIstNow = () => {
    const now = new Date();
    return new Date(now.toLocaleString("en-US", { timeZone: "Asia/Kolkata" }));
  };
  const getIstDateKey = (d) =>
    `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
  const fmtIstHHMM = (d) =>
    `${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`;
  const getScanSlot = (d) => {
    const mins = d.getHours() * 60 + d.getMinutes();
    const elapsed = mins - (9 * 60 + 15);
    if (elapsed < 5) return -1;       // before 09:20
    if (elapsed < 15) return 0;       // 09:20 opening gap slot
    if (elapsed < 60) return 1;       // 09:30 first power scan
    return Math.floor(elapsed / 60) + 1; // 10:15, 11:15 ... 15:15
  };

  const STORAGE_KEY = "ge_fno_power_scanner_v3";
  const loadSessionStore = () => {
    const ist = getIstNow();
    const dayKey = getIstDateKey(ist);
    try {
      const raw = JSON.parse(localStorage.getItem(STORAGE_KEY) || "null");
      if (raw && raw.dayKey === dayKey) return raw;
    } catch (_) {}
    return { dayKey, seen: {} };
  };
  const saveSessionStore = (store) => {
    try { localStorage.setItem(STORAGE_KEY, JSON.stringify(store)); } catch (_) {}
  };

  const clamp = (x, lo, hi) => Math.max(lo, Math.min(hi, x));

  const computePower = (r, prevEntry, slot) => {
    const pct = Number(r.pct_change) || 0;
    const ltp = Number(r.ltp) || 0;
    const vwap = Number(r.vwap || 0);
    const vp = vwap > 0 ? ((ltp - vwap) / vwap) * 100 : null;
    const high = Number(r.high || 0);
    const low = Number(r.low || 0);
    const pos = high > low ? (ltp - low) / (high - low) : (pct >= 0 ? 0.75 : 0.25);
    const refPx = prevEntry?.refPx || ltp;
    const mom = refPx > 0 ? ((ltp - refPx) / refPx) * 100 : pct * 0.4;
    const rvol = r.rvol != null && Number.isFinite(Number(r.rvol)) ? Number(r.rvol) : null;

    let rawScore =
      clamp(pct / 1.5, -1, 1) * 35 +
      clamp((vp != null ? vp : pct * 0.5) / 0.8, -1, 1) * 25 +
      (pos - 0.5) * 2 * 20 +
      clamp(mom / 0.8, -1, 1) * 20;
    const mult = rvol != null ? clamp(rvol / 1.5, 0.6, 1.4) : 1.0;
    const score = Math.round(clamp(rawScore * mult, -100, 100));

    const prevScore = prevEntry?.lastScore;
    const revUp = (prevScore != null && prevScore <= -20 && score > 0) || (pct < -0.3 && mom > 0.3 && ((vp != null && vp > 0) || score > -20));
    const revDn = (prevScore != null && prevScore >= 20 && score < 0) || (pct > 0.3 && mom < -0.3 && ((vp != null && vp < 0) || score < 20));

    let cls = "NEUTRAL";
    if (slot === 0) {
      cls = pct >= 0.5 ? "GAP UP" : pct <= -0.5 ? "GAP DOWN" : "NEUTRAL";
    } else if (revUp) {
      cls = "REVERSAL UP";
    } else if (revDn) {
      cls = "REVERSAL DOWN";
    } else if (score >= 70 && (rvol == null || rvol >= 2.0)) {
      cls = "EXTREME BULL";
    } else if (score <= -70 && (rvol == null || rvol >= 2.0)) {
      cls = "EXTREME BEAR";
    } else if (score >= 35) {
      cls = "BULLISH";
    } else if (score <= -35) {
      cls = "BEARISH";
    } else if (score >= 10) {
      cls = "MILD BULL";
    } else if (score <= -10) {
      cls = "MILD BEAR";
    }

    const ICONS = {
      "EXTREME BULL": "⇑", "EXTREME BEAR": "⇓",
      "BULLISH": "▲", "BEARISH": "▼",
      "MILD BULL": "△", "MILD BEAR": "▽",
      "REVERSAL UP": "↗", "REVERSAL DOWN": "↘",
      "GAP UP": "⇡", "GAP DOWN": "⇣",
      "NEUTRAL": "•",
    };
    return { score, cls, icon: ICONS[cls] || "•", vp, rvol };
  };

  const badgeStyle = (cls) => {
    switch (cls) {
      case "EXTREME BULL": return "bg-emerald-600 text-white font-bold";
      case "BULLISH": return "bg-emerald-600/50 text-emerald-100";
      case "MILD BULL": return "bg-emerald-900/50 text-emerald-300";
      case "EXTREME BEAR": return "bg-red-600 text-white font-bold border border-red-400";
      case "BEARISH": return "bg-red-600 text-white font-semibold";
      case "MILD BEAR": return "bg-red-700 text-white font-semibold";
      case "REVERSAL UP": return "bg-sky-500 text-white font-bold";
      case "REVERSAL DOWN": return "bg-orange-500 text-white font-bold";
      case "GAP UP": return "bg-teal-600/70 text-white";
      case "GAP DOWN": return "bg-red-700 text-white font-semibold";
      default: return "bg-slate-800 text-slate-300";
    }
  };

  async function load(refresh = 0) {
    setLoading(true);
    try {
      const r = await fetch(`/api/fno-movers?refresh=${refresh}`);
      const data = await r.json();

      // Enrich rows with 1st Seen IST time, Power Score, Power Badge & Hourly Trail
      const ist = getIstNow();
      const nowHHMM = fmtIstHHMM(ist);
      const slot = getScanSlot(ist);
      const store = loadSessionStore();

      const enrich = (list) =>
        (list || []).map((item) => {
          const prev = store.seen[item.symbol];
          const pwr = computePower(item, prev, slot);
          if (!prev) {
            store.seen[item.symbol] = {
              firstSeen: nowHHMM,
              lastSlot: slot,
              lastScore: pwr.score,
              refPx: Number(item.ltp) || 0,
              trail: pwr.icon,
            };
          } else {
            if (slot > prev.lastSlot) {
              prev.lastSlot = slot;
              prev.trail = ((prev.trail || "") + pwr.icon).slice(-8);
              prev.refPx = Number(item.ltp) || prev.refPx;
            } else if (!prev.trail) {
              prev.trail = pwr.icon;
            }
            prev.lastScore = pwr.score;
          }
          const cur = store.seen[item.symbol];
          return {
            ...item,
            first_seen: cur.firstSeen,
            power_score: pwr.score,
            power_cls: pwr.cls,
            trail: cur.trail,
            rvol_val: pwr.rvol,
            vwap_delta: pwr.vp,
            scan_time: nowHHMM,
          };
        });

      const bullish = enrich(data.bullish);
      const bearish = enrich(data.bearish);
      saveSessionStore(store);
      setPayload({ ...data, bullish, bearish, scan_hhmm: nowHHMM });
    } catch (e) {
      setPayload({ status: "error", detail: String(e), bullish: [], bearish: [] });
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    load(0);
    const id = setInterval(() => load(0), 15000);
    return () => clearInterval(id);
  }, []);

  const allRows = [...(payload?.bullish || []), ...(payload?.bearish || [])];
  const nBull = allRows.filter((r) => r.power_score >= 35).length;
  const nBear = allRows.filter((r) => r.power_score <= -35).length;
  const nRev = allRows.filter((r) => r.power_cls === "REVERSAL UP" || r.power_cls === "REVERSAL DOWN").length;
  const nExt = allRows.filter((r) => r.power_cls === "EXTREME BULL" || r.power_cls === "EXTREME BEAR").length;

  const renderTable = (title, rows, pos) => (
    <div className="rounded-xl border border-slate-800 bg-[#0C1422] overflow-hidden">
      <div className="px-4 py-1 border-b border-slate-800 flex items-center justify-between">
        <h3 className="text-xs font-bold tracking-wide text-slate-100">{title}</h3>
        <span className="text-[10px] font-mono text-slate-400">{rows.length} stocks</span>
      </div>
      <div className="overflow-x-auto">
        <table className="w-full text-[11px] leading-tight">
          <thead className="bg-slate-900/80 text-slate-400">
            <tr>
              <th className="px-1.5 py-0.5 text-left">Symbol</th>
              <th className="px-2 py-0.5 text-right">LTP</th>
              <th className="px-2 py-0.5 text-right">%</th>
              <th className="px-2 py-0.5 text-right">Score</th>
              <th className="px-2 py-0.5 text-center">Power</th>
              <th className="px-2 py-0.5 text-center">Trail</th>
              <th className="px-1.5 py-0.5 text-right">1st Seen</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-800/70 font-mono">
            {!rows.length ? (
              <tr><td colSpan={7} className="px-4 py-6 text-center text-slate-400">No F&O quotes available.</td></tr>
            ) : (
              rows.map((r) => (
                <tr
                  key={r.symbol}
                  onClick={() => {
                    if (typeof window.openStockChartModal === "function") {
                      window.openStockChartModal(r.symbol, pos ? "BULLISH" : "BEARISH", rows.map((x) => x.symbol));
                    }
                  }}
                  className="hover:bg-slate-900/70 cursor-pointer"
                >
                  <td className="px-1.5 py-0.5 font-sans font-semibold text-slate-100 whitespace-nowrap">{r.symbol}</td>
                  <td className="px-2 py-0.5 text-right text-slate-200 whitespace-nowrap">{fmtNum(r.ltp)}</td>
                  <td className={`px-2 py-0.5 text-right ${pos ? "text-emerald-400" : "text-rose-400"} whitespace-nowrap`}>{fmtPct(r.pct_change)}</td>
                  <td className="px-2 py-0.5 text-right text-slate-100 whitespace-nowrap">{r.power_score ?? "—"}</td>
                  <td className="px-2 py-0.5 text-center whitespace-nowrap">
                    <span style={r.power_cls === "REVERSAL UP" ? { backgroundColor: "#06b6d4", color: "#020617" } : r.power_cls === "REVERSAL DOWN" ? { backgroundColor: "#f59e0b", color: "#020617" } : undefined} className={`inline-block px-1.5 py-0.5 rounded text-[10px] tracking-tight whitespace-nowrap ${badgeStyle(r.power_cls)}`}>
                      {r.power_cls || "—"}
                    </span>
                  </td>
                  <td className="px-2 py-0.5 text-center text-slate-200 tracking-wider whitespace-nowrap">{r.trail || "•"}</td>
                  <td className="px-1.5 py-0.5 text-right text-sky-300 whitespace-nowrap">{r.first_seen || "—"}</td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>
    </div>
  );

  return (
    <div className="space-y-1.5">
      <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-slate-800 bg-slate-900/60 px-3 py-1">
        <div className="flex flex-wrap items-center gap-2 text-xs font-mono">
          <span className="px-2 py-0.5 rounded bg-sky-600/30 text-sky-300 font-bold">Scan {payload?.scan_hhmm || "—"}</span>
          <span className="text-emerald-400 font-semibold">Bull {nBull}</span>
          <span className="text-rose-400 font-semibold">Bear {nBear}</span>
          <span className="text-cyan-300 font-semibold">Rev {nRev}</span>
          <span className="text-amber-300 font-semibold">Ext {nExt}</span>
          <span className="text-slate-400">Universe: <span className="text-slate-200">{payload?.count ?? 0}</span> · Updated: <span className="text-slate-200">{payload?.updated_at || "—"}</span></span>
        </div>
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => { localStorage.removeItem(STORAGE_KEY); load(1); }}
            className="px-2.5 py-1 rounded border border-slate-700 bg-slate-800 hover:bg-slate-700 text-[11px] text-slate-300"
            title="Clear today's 1st Seen timestamps and trails"
          >
            Reset Session
          </button>
          <button
            type="button"
            onClick={() => load(1)}
            disabled={loading}
            className="px-3 py-1 rounded border border-slate-700 bg-slate-800 hover:bg-slate-700 text-[11px] text-slate-100"
          >
            {loading ? "Refreshing..." : "Refresh F&O Movers"}
          </button>
        </div>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-2">
        {renderTable("TOP 10 BULLISH F&O", payload?.bullish || [], true)}
        {renderTable("TOP 10 BEARISH F&O", payload?.bearish || [], false)}
      </div>
    </div>
  );
}

function App() {
  const [tab, setTab] = useState("market");
  const [autoRefresh, setAutoRefresh] = useState(true);
  const [snapshot, setSnapshot] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [selectedSymbol, setSelectedSymbol] = useState("NIFTY");
  const [intervalVal, setIntervalVal] = useState("15minute");
  const [idxMetrics, setIdxMetrics] = useState({ loading: false, sentiment: null, pcr: null, ocData: null, source: "" });

  useEffect(() => {
    let active = true;
    setIdxMetrics((prev) => ({ ...prev, loading: true }));
    const sym = (selectedSymbol || "NIFTY").toUpperCase();
    const ocSym = sym.includes("BANK")
      ? "BANKNIFTY"
      : sym.includes("FIN")
      ? "FINNIFTY"
      : sym.includes("MID")
      ? "MIDCPNIFTY"
      : sym.includes("SENSEX")
      ? "SENSEX"
      : "NIFTY";

    const pCandles = fetch(`/api/candles?symbol=${encodeURIComponent(selectedSymbol)}&interval=${encodeURIComponent(intervalVal)}`)
      .then((r) => (r.ok ? r.json() : null))
      .catch(() => null);

    const pOc = fetch(`/api/option-chain?index=${encodeURIComponent(ocSym)}`)
      .then((r) => (r.ok ? r.json() : null))
      .catch(() => null);

    Promise.all([pCandles, pOc]).then(([d, oc]) => {
      if (!active) return;
      const sent = d?.sentiment || null;
      let pcrVal =
        typeof oc?.pcr === "number"
          ? oc.pcr
          : typeof oc?.data?.pcr === "number"
          ? oc.data.pcr
          : null;

      if (pcrVal === null && oc) {
        const ce = oc.totalCeOi ?? oc.total_ce_oi ?? oc.call_oi ?? 0;
        const pe = oc.totalPeOi ?? oc.total_pe_oi ?? oc.put_oi ?? 0;
        if (ce > 0) pcrVal = pe / ce;
        else if (Array.isArray(oc.rows || oc.chain || oc.data)) {
          const rows = oc.rows || oc.chain || oc.data;
          let sumCe = 0, sumPe = 0;
          for (const row of rows) {
            sumCe += Number(row.ceOi ?? row.ce_oi ?? row.call_oi ?? 0);
            sumPe += Number(row.peOi ?? row.pe_oi ?? row.put_oi ?? 0);
          }
          if (sumCe > 0) pcrVal = sumPe / sumCe;
        }
      }

      setIdxMetrics({
        loading: false,
        sentiment: sent,
        pcr: typeof pcrVal === "number" && isFinite(pcrVal) ? pcrVal : null,
        ocData: oc || null,
        source: d?.source || "",
      });
    });

    return () => { active = false; };
  }, [selectedSymbol, intervalVal]);

  async function fetchSnapshot(force = 0) {
    setLoading(true);
    try {
      const r = await fetch(`/api/market-snapshot?force=${force}`);
      const d = await r.json();
      if (!r.ok) setError(d.detail || `Snapshot HTTP ${r.status}`);
      else { setSnapshot(d); setError(""); }
    } catch (e) {
      setError(String(e));
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    fetchSnapshot(0);
    if (!autoRefresh) return;
    const id = setInterval(() => fetchSnapshot(0), 10000);
    return () => clearInterval(id);
  }, [autoRefresh]);

  function exportJson() {
    const blob = new Blob([JSON.stringify(snapshot || {}, null, 2)], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = "the-market-observer-snapshot.json";
    a.click();
    URL.revokeObjectURL(url);
  }

  const instruments = snapshot?.instruments || [];
  const activeRatio = instruments.length ? Math.round((instruments.filter((x) => x.price != null).length / instruments.length) * 100) : 0;

  return (
    <div className="h-screen overflow-hidden bg-[#060B14] text-slate-100">
      <header className="sticky top-0 z-20 border-b border-slate-800/90 bg-[#080F1D]/95 backdrop-blur px-3 md:px-5 py-2.5">
        <div className="w-full max-w-none flex flex-wrap items-center justify-between gap-2">
          <div className="flex flex-wrap items-center gap-2">
            <button onClick={() => fetchSnapshot(1)} className="px-2.5 py-1 rounded text-[11px] font-bold bg-emerald-600 hover:bg-emerald-500 text-white">
              {loading ? "SYNCING..." : "RUN / REFRESH NOW"}
            </button>
            <button
              onClick={() => setAutoRefresh((v) => !v)}
              className={`px-2.5 py-1 rounded text-[11px] font-mono border ${
                autoRefresh ? "border-sky-400 bg-sky-500/20 text-sky-200" : "border-slate-700 bg-slate-900 text-slate-400"
              }`}
            >
              AUTO: 10S ({autoRefresh ? "ON" : "OFF"})
            </button>
            <button onClick={exportJson} className="px-2.5 py-1 rounded text-[11px] font-mono border border-slate-700 bg-slate-900 text-slate-300 hover:text-white">
              ↓ EXPORT JSON
            </button>
          </div>

          <div className="flex items-center gap-2">
            {[
              ["market", "MARKET & OPTION CHAIN"],
              ["options", "OPTION CHAIN"],
              ["movers", "F&O TOP 10 BULLISH / BEARISH"],
            ].map(([id, label]) => (
              <button
                key={id}
                onClick={() => setTab(id)}
                className={`px-3 py-1 rounded text-[11px] font-bold tracking-wide border transition ${
                  tab === id ? "bg-sky-500/20 border-sky-400 text-sky-200" : "bg-slate-900/80 border-slate-800 text-slate-400 hover:text-slate-200"
                }`}
              >
                {label}
              </button>
            ))}
          </div>

          <div className="text-right">
            <div className="text-xs font-extrabold tracking-[0.14em] text-sky-300">◎ THE MARKET — OBSERVER</div>
            <div className="text-[10px] font-mono text-slate-400">{snapshot?.updatedAtIst || "LIVE · TRACKING ACTIVE"}</div>
          </div>
        </div>
      </header>

      <main className="w-full max-w-none p-3 md:p-4">
        {error && (
          <div className="mb-3 rounded-lg border border-rose-500/40 bg-rose-950/30 px-3 py-2 text-xs text-rose-200">{error}</div>
        )}

        {tab === "market" && (
          <div className="grid grid-cols-[225px_minmax(0,1fr)_340px] gap-2 items-start">
            {/* LEFT RAIL */}
            <aside className="space-y-1.5">
              <div className="rounded-xl border border-slate-800 bg-[#0C1422] p-2">
                <div className="text-[10px] font-bold tracking-wider text-slate-400 mb-2">INDEX / OPTIONS</div>
                <BarPair
                  topLabel="Call OI"
                  topPct={41}
                  topColor="#10B981"
                  bottomLabel="Put OI"
                  bottomPct={59}
                  bottomColor="#EF4444"
                  footer={<span className="text-sky-300">Long Buildup</span>}
                />
              </div>

              <div className="rounded-xl border border-slate-800 bg-[#0C1422] p-2">
                <div className="flex items-center justify-between mb-1">
                  <span className="text-[10px] font-bold tracking-wider text-slate-400">PCR / OI DATA</span>
                  <span className="text-[10px] font-mono text-sky-300">{selectedSymbol}</span>
                </div>
                <div className="text-2xl font-mono font-extrabold text-white">
                  {idxMetrics.loading
                    ? "…"
                    : idxMetrics.pcr !== null
                    ? idxMetrics.pcr.toFixed(2)
                    : "—"}
                </div>
                <div className="text-[10px] text-slate-400 mt-1">
                  {idxMetrics.pcr !== null
                    ? `${selectedSymbol} · Live Upstox PCR`
                    : idxMetrics.sentiment?.label
                    ? `${selectedSymbol} · ${idxMetrics.sentiment.label}`
                    : "Awaiting Upstox PCR for " + selectedSymbol}
                </div>
              </div>
              <OiBiasBadge ocData={idxMetrics.ocData} loading={idxMetrics.loading} />

              <SentimentGauge
                symbol={selectedSymbol}
                sentiment={idxMetrics.sentiment}
                loading={idxMetrics.loading}
              />
</aside>

            {/* CENTER ARRAY */}
            <section>
              <div className="grid grid-cols-5 gap-1.5 mb-1.5">
                {[...instruments].sort((a, b) => {
                  const rank = (s) => {
                    const u = (s || "").toUpperCase();
                    if (u.includes("BITCOIN") || u.includes("BTC")) return 1;
                    if (u.includes("DJI") || u.includes("DOW")) return 2;
                    if (u.includes("CRUDE")) return 5;
                    if (u.includes("NASDAQ") || u.includes("NDX")) return 3;
                    if (u === "NIFTY" || u === "NIFTY 50" || u === "NIFTY50") return 8;
                    if (u.includes("BANKNIFTY") || u.includes("BANK NIFTY")) return 9;
                    if (u.includes("SENSEX")) return 10;
                    return 5;
                  };
                  return rank(a.symbol) - rank(b.symbol);
                }).map((item) => (
                  <InstrumentCard
                    key={item.symbol}
                    item={item}
                    active={selectedSymbol === item.symbol}
                    onClick={() => setSelectedSymbol(item.symbol)}
                  />
                ))}
              </div>
              <DashboardTop5Movers />
            </section>

            {/* RIGHT RAIL */}
            <aside className="space-y-1.5">
              <Top5OiSignal
                symbol={selectedSymbol}
                ocData={idxMetrics.ocData}
                loading={idxMetrics.loading}
              />

              <div className="rounded-xl border border-slate-800 bg-[#0C1422] p-2">
                <div className="text-[10px] font-bold tracking-wider text-slate-400 mb-2">RETAIL BUILDUP</div>
                <BarPair
                  topLabel="Long"
                  topPct={59}
                  topColor="#10B981"
                  bottomLabel="Short"
                  bottomPct={41}
                  bottomColor="#EF4444"
                  footer={<span className="text-emerald-400">Live Market Feed</span>}
                />
              </div>

              <div className="rounded-xl border border-slate-800 bg-[#0C1422] p-2">
                <div className="text-[10px] font-bold tracking-wider text-slate-400 mb-2">F&amp;O INSTITUTIONAL</div>
                <BarPair
                  topLabel="Long"
                  topPct={56}
                  topColor="#10B981"
                  bottomLabel="Short"
                  bottomPct={44}
                  bottomColor="#EF4444"
                  footer={<span className="text-emerald-300">Net Long</span>}
                />
              </div>

            </aside>
          </div>
        )}

        {tab === "options" && <OptionsTab />}
        {tab === "movers" && <MoversTab />}
      </main>
    </div>
  );
}

ReactDOM.createRoot(document.getElementById("root")).render(<App />);
