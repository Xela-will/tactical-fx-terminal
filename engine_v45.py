from dataclasses import dataclass, fields
import numpy as np
import pandas as pd
import yfinance as yf

WATCHLIST = {
    "EUR/USD": "EURUSD=X",
    "GBP/USD": "GBPUSD=X",
    "USD/JPY": "USDJPY=X",
    "GBP/JPY": "GBPJPY=X",
    "EUR/JPY": "EURJPY=X",
    "USD/CAD": "USDCAD=X",
    "AUD/USD": "AUDUSD=X",
    "Gold (GC=F)": "GC=F",
    "Bitcoin (BTC/USD)": "BTC-USD",
}

CURRENCY_LEGS = {
    "GC=F": ("XAU", "USD"),
    "BTC-USD": ("BTC", "USD"),
    "USDJPY=X": ("USD", "JPY"),
    "GBPJPY=X": ("GBP", "JPY"),
    "EURJPY=X": ("EUR", "JPY"),
    "EURUSD=X": ("EUR", "USD"),
    "GBPUSD=X": ("GBP", "USD"),
    "USDCAD=X": ("USD", "CAD"),
    "AUDUSD=X": ("AUD", "USD"),
}

@dataclass(frozen=True)
class ProfileConfig:
    name: str
    entry_mode: str      # "sweeps_only" | "sweep_and_tempo"
    sl_mode: str         # "wick" | "fixed_atr"
    sl_mult: float
    use_partial: bool
    tp1_rr: float
    tp2_rr: float
    spread_r: float
    trail_atr: float = 1.5

def config_from_dict(d: dict) -> ProfileConfig:
    valid = {f.name for f in fields(ProfileConfig)}
    return ProfileConfig(**{k: v for k, v in d.items() if k in valid})

def resolve_auto_profile(symbol: str) -> ProfileConfig:
    s = symbol.upper()
    if "BTC" in s or "GC=F" in s or "XAU" in s:
        return ProfileConfig("Trend (Crypto/Gold)", "sweep_and_tempo", "wick", 0.35, True, 1.5, 3.0, 0.08, 1.5)
    if "GBP" in s or "JPY" in s:
        return ProfileConfig("Volatile FX", "sweeps_only", "fixed_atr", 2.0, True, 1.0, 1.8, 0.06, 1.5)
    return ProfileConfig("Calm FX", "sweeps_only", "wick", 0.35, False, 1.0, 2.5, 0.05, 1.5)

def get_asset_specs(symbol: str):
    is_jpy = "JPY" in symbol
    is_crypto = "BTC" in symbol
    is_gold = "GC=F" in symbol
    is_usd_unit = is_crypto or is_gold
    p_dec = 1 if is_crypto else (2 if is_gold else (3 if is_jpy else 5))
    pip_scale = 1.0 if is_usd_unit else (0.01 if is_jpy else 0.0001)
    metric_label = "USD" if is_usd_unit else "Pips"
    return is_jpy, is_crypto, is_gold, is_usd_unit, p_dec, pip_scale, metric_label

def fetch_ohlc(symbol: str, interval: str = "1h", period: str = "730d", min_bars: int = 250) -> pd.DataFrame | None:
    try:
        df = yf.download(symbol, period=period, interval=interval, progress=False, auto_adjust=False)
        if df is None or df.empty:
            return None
        if isinstance(df.columns, pd.MultiIndex):
            df.columns = df.columns.get_level_values(0)
        df = df.dropna(subset=["Open", "High", "Low", "Close"]).copy()
        df.index = pd.to_datetime(df.index, utc=True)
        df = df[~df.index.duplicated(keep="first")].sort_index()
        return df if len(df) >= min_bars else None
    except Exception:
        return None

def get_ltf_squad_state(symbol: str, interval: str, period: str) -> int | None:
    df = fetch_ohlc(symbol, interval=interval, period=period, min_bars=60)
    if df is None:
        return None
    e20 = df["Close"].ewm(span=20, adjust=False).mean().iloc[-1]
    e50 = df["Close"].ewm(span=50, adjust=False).mean().iloc[-1]
    c = float(df["Close"].iloc[-1])
    return 1 if (c > e20 and e20 > e50) else (-1 if (c < e20 and e20 < e50) else 0)

def build_v45_features(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    out["ema20"] = out["Close"].ewm(span=20, adjust=False).mean()
    out["ema50"] = out["Close"].ewm(span=50, adjust=False).mean()
    out["ema200"] = out["Close"].ewm(span=200, adjust=False).mean()

    hl = out["High"] - out["Low"]
    hc = (out["High"] - out["Close"].shift(1)).abs()
    lc = (out["Low"] - out["Close"].shift(1)).abs()
    tr = pd.concat([hl, hc, lc], axis=1).max(axis=1)
    out["atr"] = tr.ewm(alpha=1 / 14, adjust=False).mean()
    out["atr_base"] = out["atr"].rolling(20, min_periods=14).mean()
    out["walking"] = out["atr"] < (out["atr_base"] * 0.75)
    out["end_to_end"] = out["atr"] > (out["atr_base"] * 1.25)

    # 14-bar Buying Possession %
    buy_press = (out["Close"] - out["Low"]).rolling(14).sum()
    tot_rng = (out["High"] - out["Low"]).rolling(14).sum().replace(0, np.nan)
    out["possession_buy"] = ((buy_press / tot_rng) * 100.0).fillna(50.0).round(0).astype(int)

    # 4H squad alignment (shifted 1 bar to prevent lookahead)
    df4 = out.resample("4h").agg({"Open": "first", "High": "max", "Low": "min", "Close": "last"}).dropna()
    df4["e20_4h"] = df4["Close"].ewm(span=20, adjust=False).mean()
    df4["e50_4h"] = df4["Close"].ewm(span=50, adjust=False).mean()
    df4["sq_4h"] = np.where(
        (df4["Close"] > df4["e20_4h"]) & (df4["e20_4h"] > df4["e50_4h"]), 1,
        np.where((df4["Close"] < df4["e20_4h"]) & (df4["e20_4h"] < df4["e50_4h"]), -1, 0),
    )
    out["sq_4h"] = df4["sq_4h"].shift(1).reindex(out.index, method="ffill").fillna(0).astype(int)

    out["sq_1h"] = np.where(
        (out["Close"] > out["ema20"]) & (out["ema20"] > out["ema50"]), 1,
        np.where((out["Close"] < out["ema20"]) & (out["ema20"] < out["ema50"]), -1, 0),
    )
    out["stance"] = np.where(
        (out["sq_1h"] == 1) & (out["sq_4h"] == 1) & (out["Close"] > out["ema200"]), 1,
        np.where((out["sq_1h"] == -1) & (out["sq_4h"] == -1) & (out["Close"] < out["ema200"]), -1, 0),
    )

    # Previous Day High / Low (Away Box / Home Line)
    daily = out.resample("1D").agg({"High": "max", "Low": "min"}).dropna()
    out["pdh"] = daily["High"].shift(1).reindex(out.index, method="ffill")
    out["pdl"] = daily["Low"].shift(1).reindex(out.index, method="ffill")

    # 1st Half (London 03:00-11:30 EST) & 2nd Half (NY 08:00-16:30 EST) rolling Goal Lines
    est = out.index.tz_convert("America/New_York")
    hr = est.hour + est.minute / 60.0
    in_ldn = np.asarray((hr >= 3.0) & (hr < 11.5), dtype=bool)
    in_ny = np.asarray((hr >= 8.0) & (hr < 16.5), dtype=bool)
    out["in_sess"] = in_ldn | in_ny

    n = len(out)
    highs = out["High"].to_numpy()
    lows = out["Low"].to_numpy()
    fh_l = np.full(n, np.nan)
    fh_h = np.full(n, np.nan)
    sh_l = np.full(n, np.nan)
    sh_h = np.full(n, np.nan)
    ldn_start = np.zeros(n, dtype=bool)
    ny_start = np.zeros(n, dtype=bool)

    cur_fh_l = cur_fh_h = cur_sh_l = cur_sh_h = np.nan
    for i in range(n):
        ls = in_ldn[i] and (i == 0 or not in_ldn[i - 1])
        ns = in_ny[i] and (i == 0 or not in_ny[i - 1])
        ldn_start[i] = ls
        ny_start[i] = ns

        if ls:
            cur_fh_l, cur_fh_h = lows[i], highs[i]
        elif in_ldn[i]:
            cur_fh_l = lows[i] if np.isnan(cur_fh_l) else min(cur_fh_l, lows[i])
            cur_fh_h = highs[i] if np.isnan(cur_fh_h) else max(cur_fh_h, highs[i])

        if ns:
            cur_sh_l, cur_sh_h = lows[i], highs[i]
        elif in_ny[i]:
            cur_sh_l = lows[i] if np.isnan(cur_sh_l) else min(cur_sh_l, lows[i])
            cur_sh_h = highs[i] if np.isnan(cur_sh_h) else max(cur_sh_h, highs[i])

        fh_l[i], fh_h[i] = cur_fh_l, cur_fh_h
        sh_l[i], sh_h[i] = cur_sh_l, cur_sh_h

    out["first_half_low"] = fh_l
    out["first_half_high"] = fh_h
    out["second_half_low"] = sh_l
    out["second_half_high"] = sh_h

    o, h, l, c = out["Open"], out["High"], out["Low"], out["Close"]
    c_prev = c.shift(1)

    def bull_sw(lvl, ok_mask):
        return ok_mask & lvl.notna() & ((o >= lvl) | (c_prev >= lvl)) & (l < lvl) & (c > lvl)

    def bear_sw(lvl, ok_mask):
        return ok_mask & lvl.notna() & ((o <= lvl) | (c_prev <= lvl)) & (h > lvl) & (c < lvl)

    ok_home = out["pdl"].shift(1).isna() | (out["pdl"] == out["pdl"].shift(1))
    ok_away = out["pdh"].shift(1).isna() | (out["pdh"] == out["pdh"].shift(1))
    ok_ldn = pd.Series(~ldn_start, index=out.index)
    ok_ny = pd.Series(~ny_start, index=out.index)

    out["bull_sweep"] = (
        bull_sw(out["pdl"], ok_home)
        | bull_sw(out["first_half_low"].shift(1), ok_ldn)
        | bull_sw(out["second_half_low"].shift(1), ok_ny)
    )
    out["bear_sweep"] = (
        bear_sw(out["pdh"], ok_away)
        | bear_sw(out["first_half_high"].shift(1), ok_ldn)
        | bear_sw(out["second_half_high"].shift(1), ok_ny)
    )
    out["bull_tempo"] = (out["ema20"] > out["ema50"]) & (l <= out["ema20"]) & (c > out["ema20"]) & (c > o) & (c > out["ema50"])
    out["bear_tempo"] = (out["ema20"] < out["ema50"]) & (h >= out["ema20"]) & (c < out["ema20"]) & (c < o) & (c < out["ema50"])
    return out.dropna(subset=["atr", "atr_base", "pdh", "pdl"])

def simulate_v45(df: pd.DataFrame, cfg: ProfileConfig, p_dec: int = 5) -> dict:
    r_list = []
    log = []
    in_pos = 0
    entry = sl = tp1 = tp2 = sl_dist = 0.0
    entry_time = ""
    trig_lbl = ""
    tp1_hit = False
    cooldown_until = -1

    idx = df.index
    h, l, c = df["High"].to_numpy(), df["Low"].to_numpy(), df["Close"].to_numpy()
    atr = df["atr"].to_numpy()
    stance = df["stance"].to_numpy()
    in_sess = df["in_sess"].to_numpy()
    walking = df["walking"].to_numpy()
    b_sw, s_sw = df["bull_sweep"].to_numpy(), df["bear_sweep"].to_numpy()
    b_tm, s_tm = df["bull_tempo"].to_numpy(), df["bear_tempo"].to_numpy()

    for i in range(1, len(df)):
        if in_pos == 1:
            if cfg.use_partial and not tp1_hit and h[i] >= tp1:
                tp1_hit = True
                sl = max(sl, entry)
            if l[i] <= sl:
                if tp1_hit:
                    runner_r = (sl - entry) / sl_dist
                    r = 0.5 * cfg.tp1_rr + 0.5 * runner_r - cfg.spread_r
                    res_txt = "TP1+TRAIL"
                else:
                    r = -1.0 - cfg.spread_r
                    res_txt = "SL"
                r_list.append(r)
                log.append({"Time (UTC)": entry_time, "Side": "LONG", "Trigger": trig_lbl, "Entry": round(entry, p_dec), "SL": round(sl, p_dec), "TP": round(tp2, p_dec), "Result": res_txt, "R": round(r, 2)})
                in_pos, tp1_hit, cooldown_until = 0, False, i + 3
            elif h[i] >= tp2:
                r = (0.5 * cfg.tp1_rr + 0.5 * cfg.tp2_rr - cfg.spread_r) if cfg.use_partial else (cfg.tp2_rr - cfg.spread_r)
                r_list.append(r)
                log.append({"Time (UTC)": entry_time, "Side": "LONG", "Trigger": trig_lbl, "Entry": round(entry, p_dec), "SL": round(sl, p_dec), "TP": round(tp2, p_dec), "Result": "TP", "R": round(r, 2)})
                in_pos, tp1_hit, cooldown_until = 0, False, i + 3
            elif cfg.use_partial and tp1_hit and cfg.trail_atr > 0:
                sl = max(sl, c[i] - atr[i] * cfg.trail_atr)
            continue

        if in_pos == -1:
            if cfg.use_partial and not tp1_hit and l[i] <= tp1:
                tp1_hit = True
                sl = min(sl, entry)
            if h[i] >= sl:
                if tp1_hit:
                    runner_r = (entry - sl) / sl_dist
                    r = 0.5 * cfg.tp1_rr + 0.5 * runner_r - cfg.spread_r
                    res_txt = "TP1+TRAIL"
                else:
                    r = -1.0 - cfg.spread_r
                    res_txt = "SL"
                r_list.append(r)
                log.append({"Time (UTC)": entry_time, "Side": "SHORT", "Trigger": trig_lbl, "Entry": round(entry, p_dec), "SL": round(sl, p_dec), "TP": round(tp2, p_dec), "Result": res_txt, "R": round(r, 2)})
                in_pos, tp1_hit, cooldown_until = 0, False, i + 3
            elif l[i] <= tp2:
                r = (0.5 * cfg.tp1_rr + 0.5 * cfg.tp2_rr - cfg.spread_r) if cfg.use_partial else (cfg.tp2_rr - cfg.spread_r)
                r_list.append(r)
                log.append({"Time (UTC)": entry_time, "Side": "SHORT", "Trigger": trig_lbl, "Entry": round(entry, p_dec), "SL": round(sl, p_dec), "TP": round(tp2, p_dec), "Result": "TP", "R": round(r, 2)})
                in_pos, tp1_hit, cooldown_until = 0, False, i + 3
            elif cfg.use_partial and tp1_hit and cfg.trail_atr > 0:
                sl = min(sl, c[i] + atr[i] * cfg.trail_atr)
            continue

        if i < cooldown_until or not in_sess[i] or walking[i] or atr[i] <= 0:
            continue

        bull_trig = b_sw[i] if cfg.entry_mode == "sweeps_only" else (b_sw[i] or b_tm[i])
        bear_trig = s_sw[i] if cfg.entry_mode == "sweeps_only" else (s_sw[i] or s_tm[i])

        if stance[i] == 1 and bull_trig:
            entry = float(c[i])
            sl_dist = atr[i] * cfg.sl_mult if cfg.sl_mode == "fixed_atr" else max(entry - (l[i] - atr[i] * cfg.sl_mult), atr[i] * 0.5)
            if sl_dist > 0:
                sl, tp1, tp2 = entry - sl_dist, entry + sl_dist * cfg.tp1_rr, entry + sl_dist * cfg.tp2_rr
                entry_time = idx[i].strftime("%Y-%m-%d %H:%M")
                trig_lbl = "ATK SWEEP" if b_sw[i] else "ATK TEMPO"
                in_pos, tp1_hit = 1, False
        elif stance[i] == -1 and bear_trig:
            entry = float(c[i])
            sl_dist = atr[i] * cfg.sl_mult if cfg.sl_mode == "fixed_atr" else max((h[i] + atr[i] * cfg.sl_mult) - entry, atr[i] * 0.5)
            if sl_dist > 0:
                sl, tp1, tp2 = entry + sl_dist, entry - sl_dist * cfg.tp1_rr, entry - sl_dist * cfg.tp2_rr
                entry_time = idx[i].strftime("%Y-%m-%d %H:%M")
                trig_lbl = "DEF SWEEP" if s_sw[i] else "DEF TEMPO"
                in_pos, tp1_hit = -1, False

    if not r_list:
        return {"trades": 0, "net_r": 0.0, "pf": 0.0, "wr": 0.0, "max_dd": 0.0, "r_list": [], "log": []}
    arr = np.array(r_list, dtype=float)
    gw = arr[arr > 0].sum()
    gl = abs(arr[arr < 0].sum())
    pf = gw / gl if gl > 0 else (9.99 if gw > 0 else 0.0)
    eq = np.concatenate(([0.0], np.cumsum(arr)))
    max_dd = float((eq - np.maximum.accumulate(eq)).min())
    return {
        "trades": len(arr),
        "net_r": round(float(arr.sum()), 2),
        "pf": round(float(pf), 2),
        "wr": round(float((arr > 0).mean() * 100.0), 1),
        "max_dd": round(max_dd, 2),
        "r_list": r_list,
        "log": log,
    }
