import streamlit as st
import yfinance as yf
import pandas as pd
import numpy as np
import plotly.graph_objects as go
from plotly.subplots import make_subplots
from streamlit_autorefresh import st_autorefresh
from datetime import datetime
import pytz
import os
import time
import threading
import requests

# =========================================================
# 1. Page Configuration & Futuristic Cyber-HUD CSS
# =========================================================
st.set_page_config(
    page_title="WAR ROOM // FX QUANT HUD",
    page_icon="⚡",
    layout="wide",
    initial_sidebar_state="expanded"
)

refresh_cycle = st_autorefresh(interval=25000, limit=2000, key="fx_stream_sync")

st.markdown("""
<style>
    @import url('https://fonts.googleapis.com/css2?family=JetBrains+Mono:wght@400;600;700&family=Orbitron:wght@500;700;900&family=Rajdhani:wght@500;600;700&display=swap');

    /* Deep Void + Tactical Blueprint Grid */
    .stApp {
        background-color: #030712;
        background-image:
            radial-gradient(circle at 18% 12%, rgba(0, 240, 255, 0.07) 0%, transparent 42%),
            radial-gradient(circle at 82% 85%, rgba(0, 255, 157, 0.06) 0%, transparent 45%),
            linear-gradient(rgba(0, 240, 255, 0.03) 1px, transparent 1px),
            linear-gradient(90deg, rgba(0, 240, 255, 0.03) 1px, transparent 1px);
        background-size: 100% 100%, 100% 100%, 36px 36px, 36px 36px;
        color: #e2e8f0;
        font-family: 'Rajdhani', sans-serif;
    }

    /* Hide default Streamlit chrome for clean HUD feel */
    #MainMenu {visibility: hidden;}
    footer {visibility: hidden;}
    header[data-testid="stHeader"] {
        background: rgba(3, 7, 18, 0.75);
        backdrop-filter: blur(12px);
        border-bottom: 1px solid rgba(0, 240, 255, 0.14);
    }

    /* Sidebar Command Deck */
    section[data-testid="stSidebar"] {
        background: linear-gradient(180deg, #050b16 0%, #02050d 100%) !important;
        border-right: 1px solid rgba(0, 240, 255, 0.22);
        box-shadow: 4px 0 28px rgba(0, 240, 255, 0.06);
    }
    section[data-testid="stSidebar"] h1,
    section[data-testid="stSidebar"] h2,
    section[data-testid="stSidebar"] h3 {
        font-family: 'Orbitron', sans-serif !important;
        color: #00f0ff !important;
        letter-spacing: 0.12em;
        text-transform: uppercase;
        text-shadow: 0 0 12px rgba(0, 240, 255, 0.45);
    }

    /* Typography */
    h1, h2, h3 {
        font-family: 'Orbitron', sans-serif !important;
        letter-spacing: 0.06em;
    }

    /* Futuristic Chamfered HUD Metric Cards */
    div[data-testid="stMetric"] {
        background: linear-gradient(145deg, rgba(10, 18, 36, 0.88) 0%, rgba(4, 9, 20, 0.94) 100%);
        border: 1px solid rgba(0, 240, 255, 0.22);
        border-left: 3px solid #00f0ff;
        border-radius: 4px 12px 4px 12px;
        padding: 16px 20px;
        box-shadow: 0 0 22px rgba(0, 240, 255, 0.07), inset 0 0 18px rgba(0, 240, 255, 0.03);
        backdrop-filter: blur(12px);
        transition: all 0.22s ease;
    }
    div[data-testid="stMetric"]:hover {
        transform: translateY(-2px);
        border-color: rgba(0, 255, 157, 0.65);
        border-left-color: #00ff9d;
        box-shadow: 0 0 28px rgba(0, 255, 157, 0.16);
    }
    div[data-testid="stMetricLabel"] p {
        font-family: 'Orbitron', sans-serif !important;
        font-size: 0.72rem !important;
        font-weight: 700 !important;
        letter-spacing: 0.14em;
        text-transform: uppercase;
        color: #7dd3fc !important;
    }
    div[data-testid="stMetricValue"] div {
        font-family: 'JetBrains Mono', monospace !important;
        font-size: 1.65rem !important;
        font-weight: 700 !important;
        color: #f8fafc !important;
        text-shadow: 0 0 10px rgba(248, 250, 252, 0.2);
    }

    /* Expanders & DataFrames */
    div[data-testid="stExpander"] {
        background: rgba(6, 12, 26, 0.72) !important;
        border: 1px solid rgba(0, 240, 255, 0.2) !important;
        border-radius: 6px !important;
        box-shadow: 0 8px 32px rgba(0, 0, 0, 0.45);
    }
    div[data-testid="stDataFrame"] {
        border: 1px solid rgba(0, 240, 255, 0.18);
        border-radius: 6px;
        overflow: hidden;
    }

    /* Neon Divider */
    hr {
        border: none;
        height: 1px;
        background: linear-gradient(90deg, transparent, rgba(0, 240, 255, 0.45), transparent);
        margin: 1.6rem 0;
    }

    /* Pulsing Live Dot Animation */
    @keyframes pulseGlow {
        0%   { box-shadow: 0 0 0 0 rgba(0, 255, 157, 0.75); }
        70%  { box-shadow: 0 0 0 9px rgba(0, 255, 157, 0); }
        100% { box-shadow: 0 0 0 0 rgba(0, 255, 157, 0); }
    }
    .live-dot {
        display: inline-block;
        width: 9px;
        height: 9px;
        background-color: #00ff9d;
        border-radius: 50%;
        margin-right: 8px;
        animation: pulseGlow 1.8s infinite;
    }

    /* HUD Banner */
    .hud-header {
        background: linear-gradient(90deg, rgba(0, 240, 255, 0.10) 0%, rgba(10, 18, 36, 0.85) 55%, rgba(0, 255, 157, 0.08) 100%);
        border: 1px solid rgba(0, 240, 255, 0.30);
        border-left: 4px solid #00f0ff;
        border-radius: 4px 14px 4px 14px;
        padding: 18px 24px;
        margin-bottom: 18px;
        display: flex;
        justify-content: space-between;
        align-items: center;
        flex-wrap: wrap;
        gap: 12px;
        box-shadow: 0 0 30px rgba(0, 240, 255, 0.08);
    }
    .hud-title {
        font-family: 'Orbitron', sans-serif;
        font-size: 1.55rem;
        font-weight: 900;
        color: #f8fafc;
        letter-spacing: 0.1em;
        margin: 0;
        text-shadow: 0 0 14px rgba(0, 240, 255, 0.45);
    }
    .hud-sub {
        font-family: 'JetBrains Mono', monospace;
        font-size: 0.78rem;
        color: #94a3b8;
        margin-top: 4px;
    }
    .hud-chip {
        font-family: 'JetBrains Mono', monospace;
        font-size: 0.76rem;
        font-weight: 700;
        padding: 6px 14px;
        border-radius: 20px;
        letter-spacing: 0.08em;
        text-transform: uppercase;
    }

    /* Directive Targeting Box */
    .directive-box {
        border-radius: 4px 14px 4px 14px;
        padding: 20px 24px;
        margin: 14px 0 18px 0;
        backdrop-filter: blur(14px);
    }
    .directive-grid {
        display: grid;
        grid-template-columns: repeat(auto-fit, minmax(150px, 1fr));
        gap: 14px;
        margin-top: 14px;
    }
    .directive-cell {
        background: rgba(3, 7, 18, 0.65);
        border: 1px solid rgba(255, 255, 255, 0.08);
        border-radius: 6px;
        padding: 10px 14px;
    }
    .directive-label {
        font-family: 'Orbitron', sans-serif;
        font-size: 0.65rem;
        color: #94a3b8;
        letter-spacing: 0.12em;
        text-transform: uppercase;
    }
    .directive-val {
        font-family: 'JetBrains Mono', monospace;
        font-size: 1.15rem;
        font-weight: 700;
        color: #f8fafc;
        margin-top: 4px;
    }
</style>
""", unsafe_allow_html=True)

# =========================================================
# 2. Curated High-Beta Roster & MTF Matrix
# =========================================================
WATCHLIST = {
    "Gold (GC=F)": "GC=F",
    "USD/JPY": "USDJPY=X",
    "GBP/JPY": "GBPJPY=X",
    "EUR/JPY": "EURJPY=X",
    "Bitcoin (BTC/USD)": "BTC-USD",
    "EUR/USD": "EURUSD=X",
    "GBP/USD": "GBPUSD=X",
    "USD/CAD": "USDCAD=X",
    "AUD/USD": "AUDUSD=X"
}

MTF_CONFIG = {
    "5m":  {"htf": "15m", "ltf_period": "5d",   "htf_period": "10d"},
    "15m": {"htf": "1h",  "ltf_period": "10d",  "htf_period": "30d"},
    "30m": {"htf": "4h",  "ltf_period": "20d",  "htf_period": "60d"},
    "1h":  {"htf": "1d",  "ltf_period": "60d",  "htf_period": "2y"},
    "4h":  {"htf": "1d",  "ltf_period": "120d", "htf_period": "2y"},
    "1d":  {"htf": "1wk", "ltf_period": "2y",   "htf_period": "5y"}
}

# =========================================================
# 3. Sidebar Command Deck
# =========================================================
st.sidebar.markdown("## ⚡ COMMAND DECK")
st.sidebar.caption(f"SYNC CYCLE #{refresh_cycle} // TELEMETRY LIVE")

timeframe = st.sidebar.selectbox("Match Timeframe (LTF)", list(MTF_CONFIG.keys()), index=1)
htf_tf = MTF_CONFIG[timeframe]["htf"]

use_htf = st.sidebar.checkbox(f"Lock {htf_tf.upper()} Macro Anchor (50 EMA)", value=True)
target_rr = st.sidebar.select_slider("Target R:R Profile", options=[1.0, 1.2, 1.5, 2.0, 2.5, 3.0], value=2.0)
trade_management = st.sidebar.selectbox(
    "Exit Protocol",
    ["No Breakeven (Pure Target/Stop)", "Move to BE at +1.0R"],
    index=0
)
stop_model = st.sidebar.selectbox(
    "Defensive Stop Logic",
    ["Structural (Recent Swing)", "Volatility (1.5x ATR)"],
    index=0
)

adx_min = st.sidebar.slider("Velocity Gate: Min ADX", min_value=15, max_value=30, value=20, step=1)
pullback_atr_depth = st.sidebar.slider("Strike Zone Tolerance (x ATR)", 0.2, 0.8, 0.45, 0.05)

st.sidebar.write("---")
st.sidebar.markdown("### 🛡️ RISK TELEMETRY")
account_nav = st.sidebar.number_input("Account NAV ($)", value=500.0, step=50.0)
risk_pct = st.sidebar.slider("Cash Risk per Trade (%)", min_value=0.5, max_value=3.0, value=1.5, step=0.5) / 100.0
max_margin_pct = st.sidebar.slider("Max Margin Cap (%)", min_value=10, max_value=50, value=30, step=5) / 100.0

# Safely extract Telegram secrets in main thread
tg_token, tg_chat_id = None, None
try:
    tg_token = st.secrets.get("TELEGRAM_BOT_TOKEN", os.getenv("TELEGRAM_BOT_TOKEN"))
    tg_chat_id = st.secrets.get("TELEGRAM_CHAT_ID", os.getenv("TELEGRAM_CHAT_ID"))
except Exception:
    tg_token = os.getenv("TELEGRAM_BOT_TOKEN")
    tg_chat_id = os.getenv("TELEGRAM_CHAT_ID")

st.sidebar.write("---")
sentinel_status = "🟢 ARMED (24/7)" if (tg_token and tg_chat_id) else "⚪ STANDBY (No TG Secrets)"
st.sidebar.caption(f"SENTINEL LINK: {sentinel_status}")

# =========================================================
# 4. Session Timing & Asset Specs
# =========================================================
est_tz = pytz.timezone("US/Eastern")
now_est = datetime.now(est_tz)

def get_asset_specs(symbol):
    is_jpy = "JPY" in symbol
    is_crypto = "BTC" in symbol
    is_gold = "GC=F" in symbol
    is_usd_unit = is_crypto or is_gold

    p_dec = 1 if is_crypto else (2 if is_gold else (3 if is_jpy else 5))
    pip_scale = 1.0 if is_usd_unit else (0.01 if is_jpy else 0.0001)
    metric_label = "USD" if is_usd_unit else "Pips"
    return is_jpy, is_crypto, is_gold, is_usd_unit, p_dec, pip_scale, metric_label

def evaluate_session_timing(ticker_label, dt, tf_label):
    if "BTC" in ticker_label:
        return True, "CRYPTO 24/7"
    if tf_label in ["4h", "1d"]:
        return True, "MACRO FRAME"
    try:
        dt_est = dt.tz_convert(est_tz) if dt.tzinfo else pytz.timezone("UTC").localize(dt).astimezone(est_tz)
    except Exception:
        dt_est = dt

    hour_est = dt_est.hour + (dt_est.minute / 60.0)

    if any(k in ticker_label for k in ["JPY", "AUD"]):
        active = (hour_est >= 19.0 or hour_est <= 4.5) or (3.0 <= hour_est <= 11.5) or (8.0 <= hour_est <= 16.3)
        return active, "TOKYO / CORE"
    if any(k in ticker_label for k in ["EUR", "GBP"]) and "USD" not in ticker_label:
        return (3.0 <= hour_est <= 12.0), "LONDON CORE"
    if any(k in ticker_label for k in ["USD", "CAD", "GC=F"]):
        active = (8.0 <= hour_est <= 16.3) or (3.0 <= hour_est <= 11.5)
        return active, "NY / LONDON"
    return True, "OPEN LIQUIDITY"

def is_session_active(ticker_label):
    return evaluate_session_timing(ticker_label, now_est, timeframe)

# =========================================================
# 5. Thread-Safe Data & Quantitative MTF Engine
# =========================================================
def fetch_ticker_raw(symbol, interval, period):
    try:
        df = yf.download(symbol, period=period, interval=interval, progress=False)
        if df is None or df.empty:
            return None
        if isinstance(df.columns, pd.MultiIndex):
            df.columns = df.columns.get_level_values(0)
        df = df.dropna(subset=['Close'])
        if len(df) < 30:
            return None
        df.index = pd.to_datetime(df.index, utc=True)
        return df[~df.index.duplicated(keep='first')].sort_index()
    except Exception:
        return None

@st.cache_data(ttl=25)
def download_clean_ticker(symbol, interval, period):
    return fetch_ticker_raw(symbol, interval, period)

def process_mtf_indicators(df_ltf, df_htf, enforce_htf, adx_threshold, pb_atr_depth):
    if df_ltf is None or len(df_ltf) < 55:
        return None

    df_ltf = df_ltf.copy()

    # Zero-lookahead HTF 50 EMA merge
    if df_htf is not None and len(df_htf) >= 30:
        df_htf = df_htf.copy()
        df_htf['HTF_50EMA'] = df_htf['Close'].ewm(span=50, adjust=False).mean()
        df_htf['HTF_Bull'] = (df_htf['Close'] > df_htf['HTF_50EMA']).astype(int)
        df_htf['HTF_Bear'] = (df_htf['Close'] < df_htf['HTF_50EMA']).astype(int)
        htf_shifted = df_htf[['HTF_50EMA', 'HTF_Bull', 'HTF_Bear']].shift(1)

        try:
            df = pd.merge_asof(df_ltf, htf_shifted, left_index=True, right_index=True, direction='backward')
            df['HTF_Bull'] = df['HTF_Bull'].fillna(0).astype(bool)
            df['HTF_Bear'] = df['HTF_Bear'].fillna(0).astype(bool)
        except Exception:
            df = df_ltf
            df['HTF_Bull'] = True
            df['HTF_Bear'] = True
            df['HTF_50EMA'] = np.nan
    else:
        df = df_ltf
        df['HTF_Bull'] = True
        df['HTF_Bear'] = True
        df['HTF_50EMA'] = np.nan

    # LTF EMAs
    df['Midfield_200EMA'] = df['Close'].ewm(span=200, adjust=False).mean()
    df['Tempo_20EMA'] = df['Close'].ewm(span=20, adjust=False).mean()

    # Wilder's ATR(14)
    hl = df['High'] - df['Low']
    hc = (df['High'] - df['Close'].shift(1)).abs()
    lc = (df['Low'] - df['Close'].shift(1)).abs()
    tr = pd.concat([hl, hc, lc], axis=1).max(axis=1)
    df['ATR_14'] = tr.ewm(alpha=1/14, adjust=False).mean()

    # Wilder's ADX(14)
    up_move = df['High'] - df['High'].shift(1)
    down_move = df['Low'].shift(1) - df['Low']
    plus_dm = np.where((up_move > down_move) & (up_move > 0), up_move, 0.0)
    minus_dm = np.where((down_move > up_move) & (down_move > 0), down_move, 0.0)

    tr_smooth = tr.ewm(alpha=1/14, adjust=False).mean()
    plus_di = 100 * (pd.Series(plus_dm, index=df.index).ewm(alpha=1/14, adjust=False).mean() / tr_smooth)
    minus_di = 100 * (pd.Series(minus_dm, index=df.index).ewm(alpha=1/14, adjust=False).mean() / tr_smooth)
    dx = 100 * ((plus_di - minus_di).abs() / (plus_di + minus_di).replace(0, np.nan)).fillna(0)
    df['ADX'] = dx.ewm(alpha=1/14, adjust=False).mean().fillna(0)

    # Wilder's RSI(14)
    delta = df['Close'].diff()
    gain = delta.where(delta > 0, 0.0).ewm(alpha=1/14, adjust=False).mean()
    loss = (-delta.where(delta < 0, 0.0)).ewm(alpha=1/14, adjust=False).mean()
    rs = gain / loss.replace(0, np.nan)
    df['RSI'] = (100 - (100 / (1 + rs))).fillna(50)

    # 200 EMA Slope Filter
    slope_diff = df['Midfield_200EMA'] - df['Midfield_200EMA'].shift(5)
    df['EMA200_Slope_Bull'] = slope_diff > (df['ATR_14'] * 0.02)
    df['EMA200_Slope_Bear'] = slope_diff < -(df['ATR_14'] * 0.02)

    # ATR-Normalized Pullback & Rejection Wick Confirmation
    box_buffer = df['ATR_14'] * pb_atr_depth
    bull_pullback = (df['Low'] <= df['Tempo_20EMA'] + box_buffer) & (df['Close'] >= df['Tempo_20EMA'] - box_buffer)
    bear_rally = (df['High'] >= df['Tempo_20EMA'] - box_buffer) & (df['Close'] <= df['Tempo_20EMA'] + box_buffer)

    body_size = (df['Close'] - df['Open']).abs()
    lower_wick = df[['Open', 'Close']].min(axis=1) - df['Low']
    upper_wick = df['High'] - df[['Open', 'Close']].max(axis=1)

    bull_rejection = (lower_wick >= body_size * 0.35) | (df['Close'] > df['Open'])
    bear_rejection = (upper_wick >= body_size * 0.35) | (df['Close'] < df['Open'])

    has_velocity = df['ADX'] >= adx_threshold
    bull_structure = (df['Close'] > df['Midfield_200EMA']) & df['EMA200_Slope_Bull'] & has_velocity
    bear_structure = (df['Close'] < df['Midfield_200EMA']) & df['EMA200_Slope_Bear'] & has_velocity

    htf_long_ok = df['HTF_Bull'] if enforce_htf else True
    htf_short_ok = df['HTF_Bear'] if enforce_htf else True

    df['Striker_Buy'] = bull_structure & bull_pullback & bull_rejection & (df['RSI'] >= 40) & (df['RSI'] <= 65) & htf_long_ok
    df['Striker_Sell'] = bear_structure & bear_rally & bear_rejection & (df['RSI'] >= 35) & (df['RSI'] <= 60) & htf_short_ok

    return df

def compute_stop_distance(df, idx, is_long, is_usd_unit, pip_scale, stop_type):
    row = df.iloc[idx]
    entry_price = row['Close']
    min_floor = (row['ATR_14'] * 0.5) if is_usd_unit else (8.0 * pip_scale)

    if "Structural" in stop_type and idx >= 6:
        swing_low = df['Low'].iloc[idx - 5:idx].min()
        swing_high = df['High'].iloc[idx - 5:idx].max()
        buffer_amt = row['ATR_14'] * 0.3
        raw_dist = (entry_price - (swing_low - buffer_amt)) if is_long else ((swing_high + buffer_amt) - entry_price)
        return max(raw_dist, min_floor)

    return max(row['ATR_14'] * 1.5, min_floor)

@st.cache_data(ttl=25)
def scan_all_markets(roster, ltf_tf, cfg, enforce_htf, adx_threshold, pb_atr_depth):
    results = {}
    for label, sym in roster.items():
        df_ltf = download_clean_ticker(sym, ltf_tf, cfg["ltf_period"])
        df_htf = download_clean_ticker(sym, cfg["htf"], cfg["htf_period"])
        if df_ltf is not None and not df_ltf.empty:
            processed = process_mtf_indicators(df_ltf, df_htf, enforce_htf, adx_threshold, pb_atr_depth)
            if processed is not None and not processed.empty:
                results[label] = processed
    return results

market_data = scan_all_markets(WATCHLIST, timeframe, MTF_CONFIG[timeframe], use_htf, adx_min, pullback_atr_depth)

if not market_data:
    st.error(f"⚠️ TELEMETRY OFFLINE: No market bars returned for `{timeframe}`. Switch timeframes or retry.")
    st.stop()

# =========================================================
# 6. Futuristic Telemetry Header & All-Pitch Radar
# =========================================================
st.markdown(f"""
<div class="hud-header">
    <div>
        <div class="hud-title">⚡ TACTICAL WAR ROOM // QUANT HUD</div>
        <div class="hud-sub">
            <span class="live-dot"></span>FEED ACTIVE &nbsp;|&nbsp;
            PITCH CLOCK: {now_est.strftime('%H:%M:%S EST')} &nbsp;|&nbsp;
            PRIMARY: {timeframe.upper()} &nbsp;|&nbsp;
            ANCHOR: {htf_tf.upper()} 50 EMA &nbsp;|&nbsp;
            VELOCITY GATE: ADX ≥ {adx_min}
        </div>
    </div>
    <div>
        <span class="hud-chip" style="background: rgba(0, 240, 255, 0.14); color: #00f0ff; border: 1px solid #00f0ff;">
            MTF ENGINE v3.0
        </span>
    </div>
</div>
""", unsafe_allow_html=True)

radar_records = []
active_buys, active_sells = [], []

for label, df_item in market_data.items():
    latest = df_item.iloc[-1]
    sym = WATCHLIST[label]
    is_jpy, is_crypto, is_gold, is_usd_unit, p_dec, pip_scale, metric_label = get_asset_specs(sym)
    session_ok, session_name = is_session_active(label)

    in_poss_tmp = bool(latest['Close'] > latest['Midfield_200EMA'])
    stop_dist_tmp = compute_stop_distance(df_item, len(df_item) - 1, in_poss_tmp, is_usd_unit, pip_scale, stop_model)
    stop_units_tmp = stop_dist_tmp / pip_scale

    status = "STANDBY"
    if bool(latest['Striker_Buy']):
        status = "🟢 BUY LOCK" if session_ok else "⏸️ BUY (OFF-HRS)"
        if session_ok:
            active_buys.append(label)
    elif bool(latest['Striker_Sell']):
        status = "🔴 SELL LOCK" if session_ok else "⏸️ SELL (OFF-HRS)"
        if session_ok:
            active_sells.append(label)

    htf_state = "🟢 BULL" if bool(latest.get('HTF_Bull', False)) else "🔴 BEAR"
    sl_display = f"${stop_units_tmp:.1f} USD" if is_usd_unit else f"{stop_units_tmp:.1f} Pips"

    radar_records.append({
        "Instrument": label,
        "Signal": status,
        f"{htf_tf.upper()} Anchor": htf_state,
        "Session": session_name if session_ok else "LOW VOL",
        "Price": f"{latest['Close']:.{p_dec}f}",
        "ADX": f"{latest['ADX']:.1f}",
        "RSI": f"{latest['RSI']:.1f}",
        "Defensive SL": sl_display
    })

if active_buys or active_sells:
    alert_parts = []
    if active_buys:
        alert_parts.append(f"🟢 **TARGET LOCK BUY:** {', '.join(active_buys)}")
    if active_sells:
        alert_parts.append(f"🔴 **TARGET LOCK SELL:** {', '.join(active_sells)}")
    st.success(" &nbsp;|&nbsp; ".join(alert_parts))
else:
    st.info(f"🛰️ **RADAR SWEEP CLEAN:** Standing by for `{timeframe.upper()}` rejection + `{htf_tf.upper()}` macro alignment.")

with st.expander("📡 ALL-PITCH RADAR MATRIX", expanded=True):
    radar_df = pd.DataFrame(radar_records)
    if not radar_df.empty:
        radar_df['Rank'] = radar_df['Signal'].apply(lambda x: 0 if ("LOCK" in x) else (1 if "⏸️" in x else 2))
        radar_df = radar_df.sort_values(by=['Rank', 'Instrument']).drop(columns=['Rank'])
        st.dataframe(radar_df, use_container_width=True, hide_index=True)

st.write("---")

# =========================================================
# 7. Detailed Pitch Focus & Risk Telemetry
# =========================================================
pitch_options = list(market_data.keys())
if "selected_pitch_key" not in st.session_state or st.session_state.selected_pitch_key not in pitch_options:
    st.session_state.selected_pitch_key = pitch_options[0]

selected_label = st.selectbox("🎯 SELECT PITCH TELEMETRY:", pitch_options, key="selected_pitch_key")

df = market_data[selected_label]
pair = WATCHLIST[selected_label]
latest = df.iloc[-1]
session_ok, session_name = is_session_active(selected_label)

is_jpy, is_crypto, is_gold, is_usd_unit, p_dec, pip_scale, metric_label = get_asset_specs(pair)
in_possession = bool(latest['Close'] > latest['Midfield_200EMA'])
htf_is_bull = bool(latest.get('HTF_Bull', False))

stop_distance_price = compute_stop_distance(df, len(df) - 1, in_possession, is_usd_unit, pip_scale, stop_model)
stop_metric = stop_distance_price / pip_scale

# OANDA Position Sizing
risk_dollars = account_nav * risk_pct
if is_usd_unit:
    margin_rate = 0.50 if is_crypto else 0.05
    max_margin_dollars = account_nav * max_margin_pct
    units_by_risk = risk_dollars / max(stop_distance_price, 1e-6)
    units_by_margin = max_margin_dollars / max(latest['Close'] * margin_rate, 1e-6)
    allowed_units = min(units_by_risk, units_by_margin)
    required_margin = allowed_units * latest['Close'] * margin_rate
    sizing_label = f"{allowed_units:.3f} BTC" if is_crypto else f"{allowed_units:.2f} oz XAU"
else:
    margin_rate = 0.05 if is_jpy else 0.02
    pip_value_std_lot = (pip_scale / latest['Close']) * 100_000 if is_jpy else 10.0
    lots_by_risk = risk_dollars / max(stop_metric * pip_value_std_lot, 1e-6)

    max_margin_dollars = account_nav * max_margin_pct
    margin_per_lot = 100_000.0 * margin_rate
    lots_by_margin = max_margin_dollars / margin_per_lot

    allowed_standard_lots = min(lots_by_risk, lots_by_margin)
    required_margin = allowed_standard_lots * margin_per_lot
    units_count = allowed_standard_lots * 100_000
    sizing_label = f"{units_count:,.0f} Units" if allowed_standard_lots < 0.1 else f"{allowed_standard_lots:.2f} Lots"

price_fmt = f"{latest['Close']:.{p_dec}f}"
status_color = "#00ff9d" if in_possession else "#ff2a5f"
status_text = "POSSESSION // ATTACKING" if in_possession else "DEFENDING // COUNTER"
htf_badge_color = "#00ff9d" if htf_is_bull else "#ff2a5f"

st.markdown(f"""
<div style="display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: 10px; margin-bottom: 1rem;">
    <h2 style="margin: 0; font-size: 1.4rem; color: #f8fafc;">
        PITCH FOCUS: <span style="color:#00f0ff;">{selected_label}</span>
        <span style="font-size: 0.85rem; color: #64748b;">[{timeframe.upper()}]</span>
    </h2>
    <div style="display: flex; gap: 8px; flex-wrap: wrap;">
        <span class="hud-chip" style="background: rgba({'0,255,157' if htf_is_bull else '255,42,95'}, 0.12);
                     color: {htf_badge_color}; border: 1px solid {htf_badge_color};">
            MACRO {htf_tf.upper()}: {'BULLISH' if htf_is_bull else 'BEARISH'}
        </span>
        <span class="hud-chip" style="background: rgba({'0,255,157' if in_possession else '255,42,95'}, 0.12);
                     color: {status_color}; border: 1px solid {status_color};">
            {status_text}
        </span>
    </div>
</div>
""", unsafe_allow_html=True)

c1, c2, c3, c4 = st.columns(4)
c1.metric("Live Market Price", price_fmt)
c2.metric("ADX Velocity", f"{latest['ADX']:.1f}", delta="TRENDING" if latest['ADX'] >= adx_min else "-CHOP ZONE")
c3.metric("Defensive Stop", f"{stop_metric:.1f} {metric_label}", f"Target: +{stop_metric * target_rr:.1f} (1:{target_rr})")
c4.metric(f"Strict Size ({risk_pct*100:.1f}%)", sizing_label, f"Margin: ${required_margin:,.2f}")

# =========================================================
# 8. Futuristic Active Directive Panel (Entry / SL / TP)
# =========================================================
active_buy = bool(latest['Striker_Buy'])
active_sell = bool(latest['Striker_Sell'])
tp_mult = float(target_rr)
mgmt_note = "PURE TARGET/STOP (NO BREAKEVEN)" if "No Breakeven" in trade_management else f"RATCHET TO BE AT +1.0R ({stop_metric:.1f} {metric_label})"

if active_buy and session_ok:
    sl_price = latest['Close'] - stop_distance_price
    tp_price = latest['Close'] + (stop_distance_price * tp_mult)
    st.markdown(f"""
    <div class="directive-box" style="background: linear-gradient(135deg, rgba(0, 255, 157, 0.12), rgba(5, 15, 25, 0.92)); border: 1px solid #00ff9d; border-left: 5px solid #00ff9d; box-shadow: 0 0 28px rgba(0, 255, 157, 0.15);">
        <div style="font-family: 'Orbitron', sans-serif; font-size: 1.05rem; font-weight: 900; color: #00ff9d; letter-spacing: 0.1em;">
            🟢 TARGET LOCKED // EXECUTE MARKET BUY (LONG)
        </div>
        <div class="directive-grid">
            <div class="directive-cell"><div class="directive-label">Entry Price</div><div class="directive-val">{latest['Close']:.{p_dec}f}</div></div>
            <div class="directive-cell"><div class="directive-label">Stop Loss (SL)</div><div class="directive-val" style="color:#ff2a5f;">{sl_price:.{p_dec}f} <span style="font-size:0.75rem;">(-{stop_metric:.1f} {metric_label})</span></div></div>
            <div class="directive-cell"><div class="directive-label">Take Profit (TP)</div><div class="directive-val" style="color:#00ff9d;">{tp_price:.{p_dec}f} <span style="font-size:0.75rem;">(+{stop_metric*tp_mult:.1f} {metric_label})</span></div></div>
            <div class="directive-cell"><div class="directive-label">Allocation</div><div class="directive-val" style="color:#00f0ff;">{sizing_label}</div></div>
        </div>
        <div style="font-family: 'JetBrains Mono', monospace; font-size: 0.78rem; color: #cbd5e1; margin-top: 12px;">
            CONFIRMATION: {htf_tf.upper()} 50 EMA ALIGNED // ADX {latest['ADX']:.1f} // PROTOCOL: {mgmt_note}
        </div>
    </div>
    """, unsafe_allow_html=True)

elif active_sell and session_ok:
    sl_price = latest['Close'] + stop_distance_price
    tp_price = latest['Close'] - (stop_distance_price * tp_mult)
    st.markdown(f"""
    <div class="directive-box" style="background: linear-gradient(135deg, rgba(255, 42, 95, 0.14), rgba(15, 5, 15, 0.92)); border: 1px solid #ff2a5f; border-left: 5px solid #ff2a5f; box-shadow: 0 0 28px rgba(255, 42, 95, 0.16);">
        <div style="font-family: 'Orbitron', sans-serif; font-size: 1.05rem; font-weight: 900; color: #ff2a5f; letter-spacing: 0.1em;">
            🔴 TARGET LOCKED // EXECUTE MARKET SELL (SHORT)
        </div>
        <div class="directive-grid">
            <div class="directive-cell"><div class="directive-label">Entry Price</div><div class="directive-val">{latest['Close']:.{p_dec}f}</div></div>
            <div class="directive-cell"><div class="directive-label">Stop Loss (SL)</div><div class="directive-val" style="color:#ff2a5f;">{sl_price:.{p_dec}f} <span style="font-size:0.75rem;">(+{stop_metric:.1f} {metric_label})</span></div></div>
            <div class="directive-cell"><div class="directive-label">Take Profit (TP)</div><div class="directive-val" style="color:#00ff9d;">{tp_price:.{p_dec}f} <span style="font-size:0.75rem;">(-{stop_metric*tp_mult:.1f} {metric_label})</span></div></div>
            <div class="directive-cell"><div class="directive-label">Allocation</div><div class="directive-val" style="color:#00f0ff;">{sizing_label}</div></div>
        </div>
        <div style="font-family: 'JetBrains Mono', monospace; font-size: 0.78rem; color: #cbd5e1; margin-top: 12px;">
            CONFIRMATION: {htf_tf.upper()} 50 EMA ALIGNED // ADX {latest['ADX']:.1f} // PROTOCOL: {mgmt_note}
        </div>
    </div>
    """, unsafe_allow_html=True)

else:
    st.markdown(f"""
    <div class="directive-box" style="background: rgba(10, 18, 36, 0.72); border: 1px solid rgba(0, 240, 255, 0.25); border-left: 4px solid #00f0ff;">
        <div style="font-family: 'Orbitron', sans-serif; font-size: 0.92rem; font-weight: 700; color: #00f0ff; letter-spacing: 0.1em;">
            🛰️ TACTICAL STANDBY // PATIENT POSSESSION
        </div>
        <div style="font-family: 'JetBrains Mono', monospace; font-size: 0.82rem; color: #94a3b8; margin-top: 8px;">
            SESSION: <span style="color:#f8fafc;">{session_name}</span> ({'ACTIVE' if session_ok else 'OFF-HOURS'}) &nbsp;|&nbsp;
            ADX: <span style="color:#f8fafc;">{latest['ADX']:.1f}</span> (GATE ≥ {adx_min}) &nbsp;|&nbsp;
            MACRO {htf_tf.upper()}: <span style="color:{htf_badge_color};">{'BULLISH' if htf_is_bull else 'BEARISH'}</span> — Awaiting clean 20 EMA strike & rejection wick.
        </div>
    </div>
    """, unsafe_allow_html=True)

# =========================================================
# 9. Neon Telemetry Pitch Chart
# =========================================================
fig = make_subplots(rows=2, cols=1, shared_xaxes=True, vertical_spacing=0.04, row_heights=[0.74, 0.26])

fig.add_trace(go.Candlestick(
    x=df.index, open=df['Open'], high=df['High'], low=df['Low'], close=df['Close'],
    increasing_line_color='#00ff9d', increasing_fillcolor='rgba(0, 255, 157, 0.72)',
    decreasing_line_color='#ff2a5f', decreasing_fillcolor='rgba(255, 42, 95, 0.72)',
    name="Price"
), row=1, col=1)

fig.add_trace(go.Scatter(
    x=df.index, y=df['Midfield_200EMA'],
    line=dict(color='#facc15', width=2), name="Midfield 200 EMA"
), row=1, col=1)

fig.add_trace(go.Scatter(
    x=df.index, y=df['Tempo_20EMA'],
    line=dict(color='#00f0ff', width=1.6, dash='dot'), name="Tempo 20 EMA"
), row=1, col=1)

if 'HTF_50EMA' in df.columns and not df['HTF_50EMA'].isna().all():
    fig.add_trace(go.Scatter(
        x=df.index, y=df['HTF_50EMA'],
        line=dict(color='#c084fc', width=2.2, dash='dash'), name=f"Macro {htf_tf.upper()} 50 EMA"
    ), row=1, col=1)

buy_plays = df[df['Striker_Buy']]
fig.add_trace(go.Scatter(
    x=buy_plays.index, y=buy_plays['Low'] * (0.999 if is_jpy or is_usd_unit else 0.9998),
    mode='markers', marker=dict(symbol='triangle-up', size=12, color='#00ff9d', line=dict(color='#ffffff', width=1)),
    name="MTF Buy"
), row=1, col=1)

sell_plays = df[df['Striker_Sell']]
fig.add_trace(go.Scatter(
    x=sell_plays.index, y=sell_plays['High'] * (1.001 if is_jpy or is_usd_unit else 1.0002),
    mode='markers', marker=dict(symbol='triangle-down', size=12, color='#ff2a5f', line=dict(color='#ffffff', width=1)),
    name="MTF Sell"
), row=1, col=1)

fig.add_trace(go.Scatter(x=df.index, y=df['ADX'], line=dict(color='#00f0ff', width=1.8), name="ADX Velocity"), row=2, col=1)
fig.add_trace(go.Scatter(x=df.index, y=df['RSI'], line=dict(color='#c084fc', width=1.3, dash='dot'), name="RSI Stamina"), row=2, col=1)
fig.add_hline(y=adx_min, line_dash="dash", line_color="rgba(0, 240, 255, 0.55)", row=2, col=1)

fig.update_layout(
    template="plotly_dark",
    paper_bgcolor="rgba(3, 7, 18, 0.0)",
    plot_bgcolor="rgba(6, 12, 26, 0.82)",
    xaxis_rangeslider_visible=False,
    height=610,
    margin=dict(l=12, r=12, t=28, b=12),
    uirevision=pair,
    font=dict(family="JetBrains Mono, monospace", size=11, color="#94a3b8"),
    legend=dict(
        orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1,
        bgcolor="rgba(0,0,0,0)", font=dict(size=11, color="#cbd5e1")
    )
)
fig.update_xaxes(showgrid=True, gridwidth=1, gridcolor="rgba(0, 240, 255, 0.06)")
fig.update_yaxes(showgrid=True, gridwidth=1, gridcolor="rgba(0, 240, 255, 0.06)")

if not is_crypto:
    fig.update_xaxes(rangebreaks=[dict(bounds=["sat", "mon"])])

st.plotly_chart(fig, use_container_width=True, key=f"pitch_{pair}")

# =========================================================
# 10. Quantitative Backtester Engine
# =========================================================
st.write("---")
st.markdown(f"### 📊 MATCH EXPECTANCY AUDIT: `{selected_label}` [{timeframe.upper()} + {htf_tf.upper()}]")

def calculate_historical_performance(df, ticker_label, is_usd_unit, pip_scale, p_dec, metric_label, rr_target, management_mode, stop_type):
    trades = []
    in_trade = False
    active = {}
    use_be = ("Move to BE" in management_mode)

    for i in range(50, len(df)):
        row = df.iloc[i]

        if in_trade:
            if active['type'] == 'BUY':
                if use_be and not active['be_triggered'] and row['High'] >= active['be_threshold']:
                    active['sl'] = active['entry']
                    active['be_triggered'] = True

                if row['Low'] <= active['sl']:
                    res = "SCRATCH" if active['be_triggered'] else "LOSS"
                    r_val = 0.0 if active['be_triggered'] else -1.0
                    trades.append({
                        "Match Time": active['time'], "Tactic": "BUY", "Entry": active['entry'],
                        "Stop Loss": active['sl'], "Target": active['tp'],
                        f"Risk ({metric_label})": active['risk'], "Result": res, "R-Return": f"{r_val:+.1f} R",
                        "r_numeric": r_val
                    })
                    in_trade = False
                elif row['High'] >= active['tp']:
                    trades.append({
                        "Match Time": active['time'], "Tactic": "BUY", "Entry": active['entry'],
                        "Stop Loss": active['sl'], "Target": active['tp'],
                        f"Risk ({metric_label})": active['risk'], "Result": "WIN", "R-Return": f"+{rr_target:.1f} R",
                        "r_numeric": rr_target
                    })
                    in_trade = False

            elif active['type'] == 'SELL':
                if use_be and not active['be_triggered'] and row['Low'] <= active['be_threshold']:
                    active['sl'] = active['entry']
                    active['be_triggered'] = True

                if row['High'] >= active['sl']:
                    res = "SCRATCH" if active['be_triggered'] else "LOSS"
                    r_val = 0.0 if active['be_triggered'] else -1.0
                    trades.append({
                        "Match Time": active['time'], "Tactic": "SELL", "Entry": active['entry'],
                        "Stop Loss": active['sl'], "Target": active['tp'],
                        f"Risk ({metric_label})": active['risk'], "Result": res, "R-Return": f"{r_val:+.1f} R",
                        "r_numeric": r_val
                    })
                    in_trade = False
                elif row['Low'] <= active['tp']:
                    trades.append({
                        "Match Time": active['time'], "Tactic": "SELL", "Entry": active['entry'],
                        "Stop Loss": active['sl'], "Target": active['tp'],
                        f"Risk ({metric_label})": active['risk'], "Result": "WIN", "R-Return": f"+{rr_target:.1f} R",
                        "r_numeric": rr_target
                    })
                    in_trade = False
            continue

        session_valid, _ = evaluate_session_timing(ticker_label, row.name, timeframe)
        if not session_valid:
            continue

        is_buy = bool(row['Striker_Buy'])
        is_sell = bool(row['Striker_Sell'])
        if not (is_buy or is_sell):
            continue

        entry_price = row['Close']
        stop_dist = compute_stop_distance(df, i, is_buy, is_usd_unit, pip_scale, stop_type)
        sl_price = (entry_price - stop_dist) if is_buy else (entry_price + stop_dist)
        tp_price = (entry_price + (stop_dist * rr_target)) if is_buy else (entry_price - (stop_dist * rr_target))
        be_trigger_price = (entry_price + stop_dist) if is_buy else (entry_price - stop_dist)

        in_trade = True
        active = {
            "time": row.name.strftime('%Y-%m-%d %H:%M'),
            "type": "BUY" if is_buy else "SELL",
            "entry": round(entry_price, p_dec),
            "sl": round(sl_price, p_dec),
            "tp": round(tp_price, p_dec),
            "be_threshold": round(be_trigger_price, p_dec),
            "be_triggered": False,
            "risk": round(stop_dist / pip_scale, 1)
        }

    return pd.DataFrame(trades)

perf_df = calculate_historical_performance(
    df, selected_label, is_usd_unit, pip_scale, p_dec, metric_label, target_rr, trade_management, stop_model
)

if not perf_df.empty:
    completed = perf_df[perf_df['Result'].isin(['WIN', 'LOSS', 'SCRATCH'])]
    wins = len(completed[completed['Result'] == 'WIN'])
    scratches = len(completed[completed['Result'] == 'SCRATCH'])
    losses = len(completed[completed['Result'] == 'LOSS'])
    total_decided = wins + losses

    win_rate = (wins / total_decided * 100) if total_decided > 0 else 0.0
    net_r = completed['r_numeric'].sum()

    b1, b2, b3, b4 = st.columns(4)
    b1.metric("Disciplined Plays", f"{len(perf_df)} Total", f"{len(completed)} Closed")
    b2.metric("Decisive Win Rate", f"{win_rate:.1f}%", f"{wins}W - {scratches}BE - {losses}L")
    b3.metric("Net Expectancy", f"{net_r:+.1f} R", delta="NET POSITIVE" if net_r > 0 else "-DRAWDOWN")
    b4.metric("Exit Protocol", "NO BE" if "No Breakeven" in trade_management else "+1.0R BE", f"Target 1:{target_rr:.1f}")

    with st.expander(f"🗂️ DETAILED MATCH CALL LOG ({len(perf_df)} PLAYS)", expanded=False):
        st.dataframe(perf_df.drop(columns=['r_numeric']).iloc[::-1], use_container_width=True, hide_index=True)
else:
    st.info(f"No setups triggered during active liquidity windows meeting {timeframe.upper()} + {htf_tf.upper()} alignment.")

# =========================================================
# 11. Thread-Safe 24/7 Telegram Sentinel Daemon
# =========================================================
def run_sentinel_background(bot_token, chat_id):
    alerted_cache = {}
    cfg_15m = MTF_CONFIG["15m"]
    rr_fixed = 2.0

    while True:
        try:
            for lbl, sym in WATCHLIST.items():
                df_ltf = fetch_ticker_raw(sym, "15m", cfg_15m["ltf_period"])
                df_htf = fetch_ticker_raw(sym, cfg_15m["htf"], cfg_15m["htf_period"])
                df_t = process_mtf_indicators(df_ltf, df_htf, True, 20, 0.45)

                if df_t is None or len(df_t) < 7:
                    continue

                closed_idx = len(df_t) - 2  # Confirmed closed 15m candle
                closed_bar = df_t.iloc[closed_idx]
                stamp = str(closed_bar.name)

                if alerted_cache.get(lbl) == stamp:
                    continue

                sess_ok, sess_name = evaluate_session_timing(lbl, datetime.now(est_tz), "15m")
                is_buy = bool(closed_bar['Striker_Buy'])
                is_sell = bool(closed_bar['Striker_Sell'])

                if (is_buy or is_sell) and sess_ok:
                    _, _, _, is_usd, p_dec_t, scale_t, m_lbl = get_asset_specs(sym)
                    stop_d = compute_stop_distance(df_t, closed_idx, is_buy, is_usd, scale_t, "Structural")
                    entry_p = closed_bar['Close']
                    dist_u = stop_d / scale_t

                    if is_buy:
                        sl_p = entry_p - stop_d
                        tp_p = entry_p + (stop_d * rr_fixed)
                        hdr = "🟢 <b>TARGET LOCK // BUY LONG</b>"
                    else:
                        sl_p = entry_p + stop_d
                        tp_p = entry_p - (stop_d * rr_fixed)
                        hdr = "🔴 <b>TARGET LOCK // SELL SHORT</b>"

                    msg = (
                        f"{hdr}\n\n"
                        f"🏟️ <b>Pitch:</b> <code>{lbl}</code> [15m + 1H]\n"
                        f"⏱️ <b>Session:</b> {sess_name}\n"
                        f"🎯 <b>Entry:</b> <code>{entry_p:.{p_dec_t}f}</code>\n"
                        f"🛑 <b>Stop Loss:</b> <code>{sl_p:.{p_dec_t}f}</code> (-{dist_u:.1f} {m_lbl})\n"
                        f"🏁 <b>Take Profit:</b> <code>{tp_p:.{p_dec_t}f}</code> (+{dist_u * rr_fixed:.1f} {m_lbl} | 1:{rr_fixed:.1f})\n"
                        f"⚡ <b>ADX:</b> {closed_bar['ADX']:.1f} | <b>RSI:</b> {closed_bar['RSI']:.1f}\n"
                        f"🛡️ <b>Protocol:</b> Pure Target/Stop (No BE)"
                    )
                    requests.post(
                        f"https://api.telegram.org/bot{bot_token}/sendMessage",
                        json={"chat_id": chat_id, "text": msg, "parse_mode": "HTML"},
                        timeout=10
                    )
                    alerted_cache[lbl] = stamp
        except Exception as e:
            print(f"[Sentinel Error] {e}")

        time.sleep(60)

@st.cache_resource
def initialize_sentinel(bot_token, chat_id):
    if bot_token and chat_id:
        t = threading.Thread(target=run_sentinel_background, args=(bot_token, chat_id), daemon=True)
        t.start()
        return True
    return False

initialize_sentinel(tg_token, tg_chat_id)