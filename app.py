import streamlit as st
import streamlit.components.v1 as components
import yfinance as yf
import pandas as pd
import numpy as np
import plotly.graph_objects as go
from plotly.subplots import make_subplots
from streamlit_autorefresh import st_autorefresh
from datetime import datetime, timedelta
import pytz
import os
import re
import time
import json
import html
import base64
import threading
import requests

try:
    from google import genai
    GENAI_AVAILABLE = True
except Exception:
    GENAI_AVAILABLE = False

# =========================================================
# 1. Page Configuration & Theme Presets
# =========================================================
st.set_page_config(
    page_title="WAR ROOM // QUANT MISSION CONTROL v6.3",
    page_icon="⚡",
    layout="wide",
    initial_sidebar_state="expanded"
)

refresh_cycle = st_autorefresh(interval=60000, limit=2000, key="fx_stream_sync")

HUD_THEMES = {
    "Cyber Cyan": {
        "primary": "#00f0ff", "primary_rgb": "0, 240, 255",
        "secondary": "#00ff9d", "secondary_rgb": "0, 255, 157",
        "danger": "#ff2a5f", "danger_rgb": "255, 42, 95",
        "warn": "#facc15", "bg": "#030712",
        "panel": "rgba(8, 15, 32, 0.86)", "sidebar_top": "#050b16", "sidebar_bot": "#02050d",
        "label": "#7dd3fc", "candle_up": "#00ff9d", "candle_down": "#ff2a5f",
        "ema200": "#facc15", "ema20": "#00f0ff", "htf_ema": "#c084fc"
    },
    "Executive Gold": {
        "primary": "#f5c542", "primary_rgb": "245, 197, 66",
        "secondary": "#34d399", "secondary_rgb": "52, 211, 153",
        "danger": "#fb7185", "danger_rgb": "251, 113, 133",
        "warn": "#f59e0b", "bg": "#070603",
        "panel": "rgba(20, 16, 8, 0.88)", "sidebar_top": "#120e05", "sidebar_bot": "#060502",
        "label": "#fde68a", "candle_up": "#f5c542", "candle_down": "#fb7185",
        "ema200": "#ffffff", "ema20": "#f5c542", "htf_ema": "#38bdf8"
    },
    "Crimson Ops": {
        "primary": "#ff2a5f", "primary_rgb": "255, 42, 95",
        "secondary": "#00ff9d", "secondary_rgb": "0, 255, 157",
        "danger": "#ff2a5f", "danger_rgb": "255, 42, 95",
        "warn": "#ff9e00", "bg": "#090306",
        "panel": "rgba(24, 8, 14, 0.88)", "sidebar_top": "#14050a", "sidebar_bot": "#070204",
        "label": "#fda4af", "candle_up": "#00ff9d", "candle_down": "#ff2a5f",
        "ema200": "#ff9e00", "ema20": "#ff2a5f", "htf_ema": "#e2e8f0"
    }
}

# =========================================================
# 2. Watchlist, Currency Matrix & MTF Config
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

CURRENCY_LEGS = {
    "GC=F":     ("XAU", "USD"),
    "BTC-USD":  ("BTC", "USD"),
    "USDJPY=X": ("USD", "JPY"),
    "GBPJPY=X": ("GBP", "JPY"),
    "EURJPY=X": ("EUR", "JPY"),
    "EURUSD=X": ("EUR", "USD"),
    "GBPUSD=X": ("GBP", "USD"),
    "USDCAD=X": ("USD", "CAD"),
    "AUDUSD=X": ("AUD", "USD")
}

MTF_CONFIG = {
    "5m":  {"htf": "15m", "ltf_period": "5d",   "htf_period": "10d"},
    "15m": {"htf": "1h",  "ltf_period": "10d",  "htf_period": "30d"},
    "30m": {"htf": "4h",  "ltf_period": "20d",  "htf_period": "60d"},
    "1h":  {"htf": "1d",  "ltf_period": "60d",  "htf_period": "2y"},
    "4h":  {"htf": "1d",  "ltf_period": "120d", "htf_period": "2y"},
    "1d":  {"htf": "1wk", "ltf_period": "2y",   "htf_period": "5y"}
}

FLOW_TIMEFRAMES = [
    ("1D",  "1d",  "1y"),
    ("4H",  "4h",  "60d"),
    ("1H",  "1h",  "30d"),
    ("30M", "30m", "20d"),
    ("15M", "15m", "10d"),
    ("5M",  "5m",  "5d"),
]

def get_secret_safe(key_name, fallback=""):
    try:
        val = st.secrets.get(key_name)
        if val:
            return str(val).strip()
    except Exception:
        pass
    return os.getenv(key_name, fallback).strip()

# =========================================================
# 3. Session State: Operator Clearance, Voice Cache & Immutable Journal
# =========================================================
if "operator_name" not in st.session_state:
    detected = ""
    try:
        qp = st.query_params.get("operator", "")
        if isinstance(qp, list):
            qp = qp[0] if qp else ""
        if qp and str(qp).strip():
            detected = str(qp).strip()
    except Exception:
        pass
    if not detected:
        try:
            if hasattr(st, "user") and st.user:
                u_name = st.user.get("name") or st.user.get("email", "").split("@")[0]
                if u_name:
                    detected = str(u_name).strip()
        except Exception:
            pass
    st.session_state.operator_name = detected
    st.session_state.operator_verified = bool(detected)
    st.session_state.welcome_synth_requested = bool(detected)

if "welcome_audio_b64" not in st.session_state:
    st.session_state.welcome_audio_b64 = ""
if "welcome_autoplay" not in st.session_state:
    st.session_state.welcome_autoplay = False
if "signal_journal" not in st.session_state:
    st.session_state.signal_journal = []

# =========================================================
# 4. Sidebar Command Deck, Execution Mode, Auto-Bench & Guru Audit
# =========================================================
st.sidebar.markdown("## ⚡ COMMAND DECK")
st.sidebar.caption(f"SYNC CYCLE #{refresh_cycle} // 60S TELEMETRY")

sidebar_op_input = st.sidebar.text_input(
    "Operator Callsign",
    value=st.session_state.operator_name or "COMMANDER",
    max_chars=24
).strip()

if sidebar_op_input and sidebar_op_input != (st.session_state.operator_name or "COMMANDER"):
    st.session_state.operator_name = sidebar_op_input
    st.session_state.operator_verified = True
    st.session_state.welcome_synth_requested = True
    try:
        st.query_params["operator"] = sidebar_op_input
    except Exception:
        pass

operator_name = st.session_state.operator_name if st.session_state.operator_name else "COMMANDER"
safe_op_html = html.escape(operator_name.upper())

theme_name = st.sidebar.selectbox("HUD Color-Way", list(HUD_THEMES.keys()), index=0)
T = HUD_THEMES[theme_name]

voice_dialect = st.sidebar.selectbox("Voice & AI Dialect", ["🇯🇲 Jamaican Patois", "🇺🇸 Plain English"], index=0)

st.sidebar.write("---")
timeframe = st.sidebar.selectbox("Match Timeframe (LTF)", list(MTF_CONFIG.keys()), index=1)
htf_tf = MTF_CONFIG[timeframe]["htf"]

entry_mode = st.sidebar.radio(
    "Execution Order Type",
    ["Market (Closed Bar)", "Limit (20 EMA)"],
    index=0,
    horizontal=True,
    help="Wired into both live brackets and the historical backtester."
)
use_limit_entry = ("Limit" in entry_mode)
order_badge = "LIMIT 20 EMA" if use_limit_entry else "MARKET CLOSE"

limit_expiry_bars = st.sidebar.slider(
    "Limit Order Expiry (Bars)",
    min_value=1, max_value=6, value=3, step=1,
    help="Bars a resting 20 EMA limit order waits for a pullback fill before canceling."
)

use_htf = st.sidebar.checkbox(f"Lock {htf_tf.upper()} Macro Anchor (50 EMA)", value=True)
enforce_ext_gate = st.sidebar.checkbox(
    "🚫 Anti-Chase Extension Gate (≤ 1.5x ATR)",
    value=True,
    help="Blocks entries when price has already stretched > 1.5x ATR away from the 20 EMA."
)
auto_bench_losers = st.sidebar.checkbox(
    "🛡️ Auto-Bench Negative-R Pitches",
    value=True,
    help="Driven strictly by True Quant Net R & PF (never Guru WR)."
)
enforce_news_shield = st.sidebar.checkbox("🚨 Red-Folder News Shield (±45m)", value=True)
show_goal_lines = st.sidebar.checkbox("🥅 Plot PDH / PDL Goal Lines", value=True)
show_guru_audit = st.sidebar.checkbox(
    "🤡 Show Guru vs. Quant WR Audit",
    value=True,
    help="Displays side-by-side inflated TP1 / Trash-Losers win rates vs. true Net R."
)
if show_guru_audit:
    guru_trash_pct = st.sidebar.slider(
        "🤡 Guru Trashed Losers (%)",
        min_value=0, max_value=80, value=60, step=10,
        help="Simulates signal portals deleting underwater cards before they hit Stop Loss."
    )
else:
    guru_trash_pct = 60

tp1_r_level = st.sidebar.select_slider(
    "TP1 / Guru Scalp Target (R)",
    options=[0.3, 0.35, 0.4, 0.5, 0.8, 1.0],
    value=0.35
)
target_rr = st.sidebar.select_slider("Primary Target TP2 (R:R)", options=[1.0, 1.2, 1.5, 2.0, 2.5, 3.0], value=1.5)
tp3_r_level = round(float(target_rr) + 1.0, 1)

trade_management = st.sidebar.selectbox(
    "Exit Protocol",
    ["No Breakeven (Pure Target/Stop)", "Move to BE at +1.0R"],
    index=0
)
stop_model = st.sidebar.selectbox(
    "Defensive Stop Logic",
    ["Volatility (1.5x ATR)", "Structural (Recent Swing)"],
    index=0
)

adx_min = st.sidebar.slider("Velocity Gate: Min ADX", min_value=15, max_value=30, value=20, step=1)
pullback_atr_depth = st.sidebar.slider("Strike Zone Tolerance (x ATR)", 0.2, 0.8, 0.45, 0.05)
max_extension_atr = st.sidebar.slider("Max Anti-Chase Extension (x ATR)", 1.0, 2.5, 1.5, 0.1)
loss_cooldown_bars = st.sidebar.slider("Post-Loss Cooldown (Bars)", min_value=0, max_value=8, value=4, step=1)
spread_r_penalty = st.sidebar.slider("Spread / Slippage Penalty (R)", min_value=0.0, max_value=0.25, value=0.08, step=0.02)

st.sidebar.write("---")
st.sidebar.markdown("### 🛡️ RISK TELEMETRY")
account_nav = st.sidebar.number_input("Account NAV ($)", value=500.0, step=50.0)
risk_pct = st.sidebar.slider("Cash Risk per Trade (%)", min_value=0.5, max_value=3.0, value=1.5, step=0.5) / 100.0
max_margin_pct = st.sidebar.slider("Max Margin Cap (%)", min_value=10, max_value=50, value=30, step=5) / 100.0
risk_dollars_preview = account_nav * risk_pct
reward_dollars_preview = risk_dollars_preview * float(target_rr)
st.sidebar.caption(
    f"RISK: ${risk_dollars_preview:,.2f} | TP2 REWARD: +${reward_dollars_preview:,.2f} | "
    f"DAILY CAP (2L): -${risk_dollars_preview * 2:,.2f}"
)

st.sidebar.write("---")
st.sidebar.markdown("### 📡 SENTINEL LINK")
tg_token = get_secret_safe("TELEGRAM_BOT_TOKEN")
tg_chat_id = get_secret_safe("TELEGRAM_CHAT_ID")
gemini_api_key = get_secret_safe("GEMINI_API_KEY")
sentinel_status = f"🟢 ARMED ({tg_chat_id})" if (tg_token and tg_chat_id) else "⚪ STANDBY (Add TG Secrets)"
st.sidebar.caption(f"TELEGRAM: {sentinel_status}")
st.sidebar.caption(f"AI MANAGER: {'🟢 GEMINI LINKED' if (gemini_api_key and GENAI_AVAILABLE) else '⚪ STANDBY (Add GEMINI_API_KEY)'}")

if tg_token and tg_chat_id:
    if st.sidebar.button("📡 TEST TELEGRAM PING", use_container_width=True):
        try:
            r = requests.post(
                f"https://api.telegram.org/bot{tg_token}/sendMessage",
                json={
                    "chat_id": tg_chat_id,
                    "text": (
                        f"⚡ <b>WAR ROOM v6.3 LINK VERIFIED</b>\n"
                        f"Operator: <code>{safe_op_html}</code>\n"
                        f"Order Mode: {order_badge} | TP1 {tp1_r_level}R / TP2 {target_rr:.1f}R / TP3 {tp3_r_level}R | "
                        f"Ext Gate: {'ON' if enforce_ext_gate else 'OFF'} | Auto-Bench: {'ON' if auto_bench_losers else 'OFF'}"
                    ),
                    "parse_mode": "HTML"
                },
                timeout=10
            )
            if r.status_code == 200:
                st.sidebar.success("Ping delivered to Telegram.")
            else:
                st.sidebar.error(f"Telegram rejected ping ({r.status_code}).")
        except Exception as e:
            st.sidebar.error(f"Ping failed: {e}")

# =========================================================
# 5. Dynamic Cyber-HUD CSS
# =========================================================
st.markdown(f"""
<style>
@import url('https://fonts.googleapis.com/css2?family=JetBrains+Mono:wght@400;600;700&family=Orbitron:wght@500;700;900&family=Rajdhani:wght@500;600;700&display=swap');

.stApp {{
    background-color: {T['bg']};
    background-image:
        radial-gradient(circle at 16% 10%, rgba({T['primary_rgb']}, 0.09) 0%, transparent 40%),
        radial-gradient(circle at 84% 88%, rgba({T['secondary_rgb']}, 0.06) 0%, transparent 44%),
        linear-gradient(rgba({T['primary_rgb']}, 0.032) 1px, transparent 1px),
        linear-gradient(90deg, rgba({T['primary_rgb']}, 0.032) 1px, transparent 1px);
    background-size: 100% 100%, 100% 100%, 34px 34px, 34px 34px;
    color: #e2e8f0;
    font-family: 'Rajdhani', sans-serif;
}}
#MainMenu {{visibility: hidden;}}
footer {{visibility: hidden;}}
header[data-testid="stHeader"] {{
    background: rgba(3, 7, 18, 0.72);
    backdrop-filter: blur(12px);
    border-bottom: 1px solid rgba({T['primary_rgb']}, 0.16);
}}
section[data-testid="stSidebar"] {{
    background: linear-gradient(180deg, {T['sidebar_top']} 0%, {T['sidebar_bot']} 100%) !important;
    border-right: 1px solid rgba({T['primary_rgb']}, 0.25);
    box-shadow: 4px 0 28px rgba({T['primary_rgb']}, 0.07);
}}
section[data-testid="stSidebar"] h1,
section[data-testid="stSidebar"] h2,
section[data-testid="stSidebar"] h3 {{
    font-family: 'Orbitron', sans-serif !important;
    color: {T['primary']} !important;
    letter-spacing: 0.12em;
    text-transform: uppercase;
    text-shadow: 0 0 12px rgba({T['primary_rgb']}, 0.45);
}}
h1, h2, h3 {{ font-family: 'Orbitron', sans-serif !important; letter-spacing: 0.06em; }}
div[data-testid="stMetric"] {{
    background: linear-gradient(145deg, {T['panel']} 0%, rgba(4, 8, 18, 0.95) 100%);
    border: 1px solid rgba({T['primary_rgb']}, 0.22);
    border-left: 3px solid {T['primary']};
    border-radius: 4px 12px 4px 12px;
    padding: 15px 18px;
    box-shadow: 0 0 22px rgba({T['primary_rgb']}, 0.07), inset 0 0 16px rgba({T['primary_rgb']}, 0.03);
    backdrop-filter: blur(12px);
    transition: all 0.22s ease;
}}
div[data-testid="stMetric"]:hover {{
    transform: translateY(-2px);
    border-color: rgba({T['secondary_rgb']}, 0.65);
    border-left-color: {T['secondary']};
    box-shadow: 0 0 28px rgba({T['secondary_rgb']}, 0.16);
}}
div[data-testid="stMetricLabel"] p {{
    font-family: 'Orbitron', sans-serif !important;
    font-size: 0.68rem !important;
    font-weight: 700 !important;
    letter-spacing: 0.13em;
    text-transform: uppercase;
    color: {T['label']} !important;
}}
div[data-testid="stMetricValue"] div {{
    font-family: 'JetBrains Mono', monospace !important;
    font-size: 1.40rem !important;
    font-weight: 700 !important;
    color: #f8fafc !important;
}}
div[data-testid="stExpander"] {{
    background: rgba(6, 12, 26, 0.72) !important;
    border: 1px solid rgba({T['primary_rgb']}, 0.22) !important;
    border-radius: 6px !important;
}}
div[data-testid="stDataFrame"] {{
    border: 1px solid rgba({T['primary_rgb']}, 0.2);
    border-radius: 6px;
}}
.stButton > button {{
    font-family: 'Orbitron', sans-serif !important;
    letter-spacing: 0.08em;
    font-size: 0.74rem !important;
    font-weight: 700 !important;
    border-radius: 6px;
    border: 1px solid rgba({T['primary_rgb']}, 0.55);
    background: linear-gradient(135deg, rgba({T['primary_rgb']}, 0.16), rgba({T['secondary_rgb']}, 0.12));
    color: #f8fafc;
}}
.stButton > button:hover {{
    border-color: {T['secondary']};
    box-shadow: 0 0 18px rgba({T['secondary_rgb']}, 0.38);
}}
hr {{
    border: none;
    height: 1px;
    background: linear-gradient(90deg, transparent, rgba({T['primary_rgb']}, 0.45), transparent);
    margin: 1.4rem 0;
}}
@keyframes tickerScroll {{
    0%   {{ transform: translateX(0%); }}
    100% {{ transform: translateX(-50%); }}
}}
.ticker-wrap {{
    width: 100%; overflow: hidden;
    background: rgba(2, 6, 16, 0.92);
    border: 1px solid rgba({T['primary_rgb']}, 0.26);
    border-radius: 6px; padding: 8px 0; margin-bottom: 14px;
    box-shadow: 0 0 20px rgba({T['primary_rgb']}, 0.08);
}}
.ticker-track {{ display: inline-flex; white-space: nowrap; animation: tickerScroll 36s linear infinite; }}
.ticker-track:hover {{ animation-play-state: paused; }}
.ticker-item {{
    font-family: 'JetBrains Mono', monospace; font-size: 0.80rem;
    padding: 0 22px; border-right: 1px solid rgba({T['primary_rgb']}, 0.16); color: #e2e8f0;
}}
@keyframes pulseGlow {{
    0%   {{ box-shadow: 0 0 0 0 rgba({T['secondary_rgb']}, 0.75); }}
    70%  {{ box-shadow: 0 0 0 8px rgba({T['secondary_rgb']}, 0); }}
    100% {{ box-shadow: 0 0 0 0 rgba({T['secondary_rgb']}, 0); }}
}}
.live-dot {{
    display: inline-block; width: 8px; height: 8px;
    background-color: {T['secondary']}; border-radius: 50%;
    margin-right: 7px; animation: pulseGlow 1.8s infinite;
}}
.dead-dot {{
    display: inline-block; width: 8px; height: 8px;
    background-color: #475569; border-radius: 50%; margin-right: 7px;
}}
.clearance-gate {{
    background: linear-gradient(135deg, rgba({T['primary_rgb']}, 0.14), rgba(4, 10, 24, 0.94));
    border: 1px solid {T['primary']}; border-left: 5px solid {T['secondary']};
    border-radius: 6px 14px 6px 14px; padding: 16px 22px; margin-bottom: 14px;
    box-shadow: 0 0 32px rgba({T['primary_rgb']}, 0.15);
}}
.hud-header {{
    background: linear-gradient(90deg, rgba({T['primary_rgb']}, 0.11) 0%, {T['panel']} 55%, rgba({T['secondary_rgb']}, 0.08) 100%);
    border: 1px solid rgba({T['primary_rgb']}, 0.34); border-left: 4px solid {T['primary']};
    border-radius: 4px 14px 4px 14px; padding: 16px 22px; margin-bottom: 14px;
    display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 12px;
    box-shadow: 0 0 28px rgba({T['primary_rgb']}, 0.09);
}}
.hud-title {{
    font-family: 'Orbitron', sans-serif; font-size: 1.48rem; font-weight: 900;
    color: #f8fafc; letter-spacing: 0.1em; text-shadow: 0 0 14px rgba({T['primary_rgb']}, 0.45);
}}
.hud-sub {{ font-family: 'JetBrains Mono', monospace; font-size: 0.75rem; color: #94a3b8; margin-top: 4px; }}
.hud-chip {{
    font-family: 'JetBrains Mono', monospace; font-size: 0.73rem; font-weight: 700;
    padding: 5px 12px; border-radius: 20px; letter-spacing: 0.08em; text-transform: uppercase;
}}
.clock-grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(165px, 1fr)); gap: 10px; margin-bottom: 14px; }}
.clock-pod {{
    background: {T['panel']}; border: 1px solid rgba({T['primary_rgb']}, 0.20);
    border-radius: 6px; padding: 10px 14px; display: flex; justify-content: space-between; align-items: center;
}}
.clock-city {{ font-family: 'Orbitron', sans-serif; font-size: 0.72rem; font-weight: 700; color: {T['label']}; letter-spacing: 0.1em; }}
.clock-time {{ font-family: 'JetBrains Mono', monospace; font-size: 1.05rem; font-weight: 700; color: #f8fafc; }}
.hud-card {{
    background: {T['panel']}; border: 1px solid rgba({T['primary_rgb']}, 0.22);
    border-radius: 6px 12px 6px 12px; padding: 14px 18px; margin-bottom: 14px;
}}
.poss-bar-outer {{
    width: 100%; height: 12px; background: rgba({T['danger_rgb']}, 0.32);
    border-radius: 99px; overflow: hidden; border: 1px solid rgba(255,255,255,0.1); margin: 8px 0;
}}
.poss-bar-fill {{
    height: 100%; background: linear-gradient(90deg, {T['primary']}, {T['secondary']});
    box-shadow: 0 0 12px rgba({T['secondary_rgb']}, 0.65);
}}
.pwr-pill {{
    display: inline-block; font-family: 'JetBrains Mono', monospace; font-size: 0.75rem;
    font-weight: 700; padding: 4px 10px; margin: 4px 6px 0 0; border-radius: 5px;
}}
.flow-grid {{ display: grid; grid-template-columns: repeat(6, 1fr); gap: 8px; margin: 8px 0 12px 0; }}
.flow-pod {{
    background: rgba(4, 10, 22, 0.88); border: 1px solid rgba({T['primary_rgb']}, 0.20);
    border-radius: 6px; padding: 8px 10px; text-align: center;
}}
.flow-tf {{ font-family: 'Orbitron', sans-serif; font-size: 0.68rem; color: #94a3b8; letter-spacing: 0.1em; }}
.flow-state {{ font-family: 'JetBrains Mono', monospace; font-size: 0.82rem; font-weight: 700; margin-top: 3px; }}
.squad-grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(135px, 1fr)); gap: 10px; margin: 8px 0 12px 0; }}
.squad-tile {{
    background: rgba(4, 10, 22, 0.82); border: 1px solid rgba({T['primary_rgb']}, 0.20);
    border-radius: 6px; padding: 8px 12px;
}}
.squad-lbl {{ font-family: 'Orbitron', sans-serif; font-size: 0.60rem; color: #94a3b8; letter-spacing: 0.11em; text-transform: uppercase; }}
.squad-val {{ font-family: 'JetBrains Mono', monospace; font-size: 0.84rem; font-weight: 700; margin-top: 3px; }}
.struct-bar-wrap {{
    position: relative; width: 100%; height: 10px;
    background: linear-gradient(90deg, rgba({T['secondary_rgb']}, 0.35), rgba(148,163,184,0.18), rgba({T['danger_rgb']}, 0.35));
    border-radius: 99px; margin: 10px 0 6px 0; border: 1px solid rgba(255,255,255,0.12);
}}
.struct-dot {{
    position: absolute; top: -4px; width: 16px; height: 16px; border-radius: 50%;
    background: {T['primary']}; border: 2px solid #030712;
    box-shadow: 0 0 10px {T['primary']}; transform: translateX(-50%);
}}
.kernel-console {{
    background: rgba(2, 6, 14, 0.94); border: 1px solid rgba({T['primary_rgb']}, 0.28);
    border-left: 3px solid {T['secondary']}; border-radius: 6px; padding: 12px 16px;
    font-family: 'JetBrains Mono', monospace; font-size: 0.73rem; line-height: 1.56;
    color: #94a3b8; margin-bottom: 14px;
}}
.kernel-line-ok {{ color: {T['secondary']}; }}
.kernel-line-pri {{ color: {T['primary']}; }}
.kernel-line-warn {{ color: {T['warn']}; }}
.kernel-line-red {{ color: {T['danger']}; }}
.directive-box {{ border-radius: 4px 14px 4px 14px; padding: 16px 20px; margin: 8px 0 12px 0; backdrop-filter: blur(14px); }}
.directive-grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(110px, 1fr)); gap: 8px; margin-top: 10px; }}
.directive-cell {{ background: rgba(3, 7, 18, 0.72); border: 1px solid rgba(255, 255, 255, 0.08); border-radius: 6px; padding: 8px 10px; }}
.directive-label {{ font-family: 'Orbitron', sans-serif; font-size: 0.59rem; color: #94a3b8; letter-spacing: 0.11em; text-transform: uppercase; }}
.directive-val {{ font-family: 'JetBrains Mono', monospace; font-size: 0.96rem; font-weight: 700; color: #f8fafc; margin-top: 3px; }}
.blocker-pill {{
    display: inline-block; font-family: 'JetBrains Mono', monospace; font-size: 0.72rem;
    padding: 3px 9px; margin: 4px 5px 0 0; border-radius: 4px;
    background: rgba({T['danger_rgb']}, 0.14); border: 1px solid rgba({T['danger_rgb']}, 0.50); color: #fecdd3;
}}
.inval-strip {{
    margin-top: 10px; padding: 7px 10px; border-radius: 5px;
    background: rgba(250, 204, 21, 0.10); border-left: 3px solid {T['warn']};
    font-family: 'JetBrains Mono', monospace; font-size: 0.73rem; color: #fef08a;
}}
.score-col-card {{
    background: rgba(4, 10, 22, 0.86); border: 1px solid rgba({T['primary_rgb']}, 0.22);
    border-radius: 8px; padding: 12px 14px;
}}
.check-row {{
    font-family: 'JetBrains Mono', monospace; font-size: 0.74rem; padding: 4px 0;
    border-bottom: 1px solid rgba(255,255,255,0.05); display: flex; justify-content: space-between;
}}
.guru-banner {{
    background: linear-gradient(135deg, rgba(250, 204, 21, 0.10), rgba({T['danger_rgb']}, 0.10));
    border: 1px solid rgba(250, 204, 21, 0.45); border-left: 4px solid {T['warn']};
    border-radius: 8px; padding: 14px 18px; margin: 12px 0;
}}
.ai-debrief-box {{
    background: linear-gradient(135deg, rgba({T['primary_rgb']}, 0.10), rgba(5, 11, 24, 0.94));
    border: 1px solid rgba({T['primary_rgb']}, 0.40); border-left: 4px solid {T['primary']};
    border-radius: 6px 12px 6px 12px; padding: 14px 18px; margin-top: 10px;
    font-family: 'Rajdhani', sans-serif; font-size: 1.0rem; line-height: 1.5; color: #e2e8f0;
}}
</style>
""", unsafe_allow_html=True)

# =========================================================
# 6. Visitor Clearance Check-In Panel (First Visit)
# =========================================================
if not st.session_state.operator_verified:
    st.markdown(f"""
<div class="clearance-gate">
<div style="font-family:'Orbitron',sans-serif; font-size:0.95rem; font-weight:900; color:{T['primary']}; letter-spacing:0.12em;">
🔐 BIOMETRIC OPERATOR CHECK-IN // IDENTIFY CALLSIGN FOR VOICE BRIEFING
</div>
<div style="font-family:'JetBrains Mono',monospace; font-size:0.78rem; color:#94a3b8; margin-top:4px;">
Enter your name below to personalize Mission Control telemetry and unlock your live audio welcome.
</div>
</div>
""", unsafe_allow_html=True)
    with st.form("operator_clearance_form", clear_on_submit=False):
        gc1, gc2 = st.columns([3, 1.4])
        visitor_input = gc1.text_input("Visitor Name / Callsign", placeholder="e.g. Alex", label_visibility="collapsed")
        submitted = gc2.form_submit_button("⚡ INITIALIZE & WELCOME", use_container_width=True)
        if submitted:
            chosen = visitor_input.strip() or "COMMANDER"
            st.session_state.operator_name = chosen
            st.session_state.operator_verified = True
            st.session_state.welcome_synth_requested = True
            try:
                st.query_params["operator"] = chosen
            except Exception:
                pass
            st.rerun()

# =========================================================
# 7. Red-Folder Economic News Shield (Thread-Safe Raw + Cached)
# =========================================================
est_tz = pytz.timezone("US/Eastern")
now_est = datetime.now(est_tz)
now_utc = datetime.now(pytz.UTC)

def fetch_red_folder_news_raw():
    url = "https://nfs.faireconomy.media/ff_calendar_thisweek.json"
    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}
    tracked_ccy = {"USD", "EUR", "GBP", "JPY", "CAD", "AUD"}
    try:
        resp = requests.get(url, headers=headers, timeout=8)
        if resp.status_code != 200:
            return [], f"STANDBY (HTTP {resp.status_code})"
        raw_events = resp.json()
        parsed = []
        for ev in raw_events:
            if str(ev.get("impact", "")).lower() != "high":
                continue
            ccy = str(ev.get("country", "")).upper()
            if ccy not in tracked_ccy:
                continue
            dt_str = ev.get("date", "")
            try:
                dt_utc = pd.to_datetime(dt_str, utc=True).to_pydatetime()
                dt_est_ev = dt_utc.astimezone(est_tz)
                parsed.append({
                    "title": str(ev.get("title", "High Impact Event")),
                    "country": ccy,
                    "dt_utc": dt_utc,
                    "time_est": dt_est_ev.strftime("%a %I:%M %p EST"),
                    "forecast": str(ev.get("forecast", "") or "—"),
                    "previous": str(ev.get("previous", "") or "—")
                })
            except Exception:
                continue
        parsed.sort(key=lambda x: x["dt_utc"])
        return parsed, "ONLINE"
    except Exception:
        return [], "OFFLINE / RATE-LIMITED"

@st.cache_data(ttl=1800)
def fetch_red_folder_news():
    return fetch_red_folder_news_raw()

red_news_events, news_feed_status = fetch_red_folder_news()

def evaluate_news_shield(symbol, events, ref_utc, window_before=45, window_after=30):
    if not events:
        return False, None, None
    b_c, q_c = CURRENCY_LEGS.get(symbol, (None, None))
    relevant_ccy = {c for c in (b_c, q_c) if c and c not in ("XAU", "BTC")}
    if symbol in ("GC=F", "BTC-USD"):
        relevant_ccy.add("USD")

    upcoming_next = None
    for ev in events:
        if ev["country"] not in relevant_ccy:
            continue
        mins_away = (ev["dt_utc"] - ref_utc).total_seconds() / 60.0
        if -window_after <= mins_away <= window_before:
            return True, ev, mins_away
        if mins_away > window_before and upcoming_next is None:
            upcoming_next = (ev, mins_away)
    return False, (upcoming_next[0] if upcoming_next else None), (upcoming_next[1] if upcoming_next else None)

def get_global_next_red_news(events, ref_utc):
    for ev in events:
        mins = (ev["dt_utc"] - ref_utc).total_seconds() / 60.0
        if mins >= -30:
            return ev, mins
    return None, None

# =========================================================
# 8. Session Timing, Clocks, Projection & Asset Specs
# =========================================================
def is_fx_weekend(dt_est):
    wd = dt_est.weekday()
    hr = dt_est.hour + dt_est.minute / 60.0
    if wd == 4 and hr >= 17.0:
        return True
    if wd == 5:
        return True
    if wd == 6 and hr < 17.0:
        return True
    return False

def get_killzone_countdown(dt_est):
    if is_fx_weekend(dt_est):
        return "FX WEEKEND // OPENS SUN 17:00 EST"
    hr = dt_est.hour + dt_est.minute / 60.0
    if 3.0 <= hr < 6.0:
        return "🟢 LONDON KILLZONE LIVE"
    if 8.0 <= hr < 11.5:
        return "🟢 NY KILLZONE LIVE"

    candidates = []
    for target_hr, name in [(3, "LONDON KZ"), (8, "NY KZ")]:
        t = dt_est.replace(hour=target_hr, minute=0, second=0, microsecond=0)
        if t <= dt_est:
            t += timedelta(days=1)
        candidates.append((t - dt_est, name))
    delta, next_name = min(candidates, key=lambda x: x[0])
    total_mins = int(delta.total_seconds() // 60)
    h, m = divmod(total_mins, 60)
    return f"NEXT {next_name}: {h:02d}H {m:02d}M"

def get_asset_specs(symbol):
    is_jpy = "JPY" in symbol
    is_crypto = "BTC" in symbol
    is_gold = "GC=F" in symbol
    is_usd_unit = is_crypto or is_gold

    p_dec = 1 if is_crypto else (2 if is_gold else (3 if is_jpy else 5))
    pip_scale = 1.0 if is_usd_unit else (0.01 if is_jpy else 0.0001)
    metric_label = "USD" if is_usd_unit else "Pips"
    return is_jpy, is_crypto, is_gold, is_usd_unit, p_dec, pip_scale, metric_label

def get_session_bucket(dt):
    try:
        dt_est = dt.tz_convert(est_tz) if dt.tzinfo else pytz.timezone("UTC").localize(dt).astimezone(est_tz)
    except Exception:
        dt_est = dt
    hr = dt_est.hour + (dt_est.minute / 60.0)
    if 8.0 <= hr < 12.0:
        return "NY / London Overlap"
    if 12.0 <= hr < 17.0:
        return "New York PM"
    if 3.0 <= hr < 8.0:
        return "London Core"
    return "Tokyo / Asia"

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

def project_trading_timestamp(start_ts, n_bars, bar_delta, is_crypto):
    ts = start_ts
    steps = 0
    while steps < n_bars:
        ts = ts + bar_delta
        if not is_crypto:
            if ts.weekday() == 5:
                ts = ts + pd.Timedelta(days=2)
            elif ts.weekday() == 6:
                ts = ts + pd.Timedelta(days=1)
        steps += 1
    return ts

# =========================================================
# 9. Split LTF/HTF Caching, MTF Signal Engine, Limit + MFE Backtester & Guru Audit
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

@st.cache_data(ttl=55)
def download_ltf_ticker(symbol, interval, period):
    return fetch_ticker_raw(symbol, interval, period)

@st.cache_data(ttl=300)
def download_htf_ticker(symbol, interval, period):
    return fetch_ticker_raw(symbol, interval, period)

def process_mtf_indicators(df_ltf, df_htf, enforce_htf, adx_threshold, pb_atr_depth, use_ext_gate=True, max_ext_atr=1.5):
    if df_ltf is None or len(df_ltf) < 55:
        return None

    df_ltf = df_ltf.copy()

    # Zero-lookahead HTF 50 EMA Anchor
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

    df['Midfield_200EMA'] = df['Close'].ewm(span=200, adjust=False).mean()
    df['Tempo_20EMA'] = df['Close'].ewm(span=20, adjust=False).mean()

    # Wilder's ATR(14)
    hl = df['High'] - df['Low']
    hc = (df['High'] - df['Close'].shift(1)).abs()
    lc = (df['Low'] - df['Close'].shift(1)).abs()
    tr = pd.concat([hl, hc, lc], axis=1).max(axis=1)
    df['ATR_14'] = tr.ewm(alpha=1/14, adjust=False).mean()
    df['ATR_BASE'] = df['ATR_14'].rolling(50, min_periods=14).mean()

    # Extension distance from 20 EMA in ATR units (Anti-Chase Gate)
    atr_safe_series = df['ATR_14'].replace(0, np.nan)
    df['Ext_ATR'] = ((df['Close'] - df['Tempo_20EMA']) / atr_safe_series).fillna(0.0)
    not_extended = (df['Ext_ATR'].abs() <= max_ext_atr) if use_ext_gate else True

    # Wilder's Directional Movement (+DI / -DI) & ADX(14)
    up_move = df['High'] - df['High'].shift(1)
    down_move = df['Low'].shift(1) - df['Low']
    plus_dm = np.where((up_move > down_move) & (up_move > 0), up_move, 0.0)
    minus_dm = np.where((down_move > up_move) & (down_move > 0), down_move, 0.0)

    tr_smooth = tr.ewm(alpha=1/14, adjust=False).mean()
    plus_di = 100 * (pd.Series(plus_dm, index=df.index).ewm(alpha=1/14, adjust=False).mean() / tr_smooth)
    minus_di = 100 * (pd.Series(minus_dm, index=df.index).ewm(alpha=1/14, adjust=False).mean() / tr_smooth)
    df['Plus_DI'] = plus_di.fillna(0)
    df['Minus_DI'] = minus_di.fillna(0)
    dx = 100 * ((df['Plus_DI'] - df['Minus_DI']).abs() / (df['Plus_DI'] + df['Minus_DI']).replace(0, np.nan)).fillna(0)
    df['ADX'] = dx.ewm(alpha=1/14, adjust=False).mean().fillna(0)

    # Wilder's RSI(14)
    delta = df['Close'].diff()
    gain = delta.where(delta > 0, 0.0).ewm(alpha=1/14, adjust=False).mean()
    loss = (-delta.where(delta < 0, 0.0)).ewm(alpha=1/14, adjust=False).mean()
    rs = gain / loss.replace(0, np.nan)
    df['RSI'] = (100 - (100 / (1 + rs))).fillna(50)

    # Early-trend responsive 200 EMA slope
    slope_diff = df['Midfield_200EMA'] - df['Midfield_200EMA'].shift(5)
    df['EMA200_Slope_Bull'] = slope_diff > (df['ATR_14'] * 0.015)
    df['EMA200_Slope_Bear'] = slope_diff < -(df['ATR_14'] * 0.015)

    # Discounted ATR Pullback Zone
    box_buffer = df['ATR_14'] * pb_atr_depth
    df['Bull_Pullback'] = (df['Low'] <= df['Tempo_20EMA'] + (box_buffer * 0.5)) & (df['Close'] >= df['Tempo_20EMA'] - box_buffer)
    df['Bear_Rally'] = (df['High'] >= df['Tempo_20EMA'] - (box_buffer * 0.5)) & (df['Close'] <= df['Tempo_20EMA'] + box_buffer)

    body_size = (df['Close'] - df['Open']).abs()
    lower_wick = df[['Open', 'Close']].min(axis=1) - df['Low']
    upper_wick = df['High'] - df[['Open', 'Close']].max(axis=1)

    df['Bull_Rejection'] = (lower_wick >= body_size * 0.45) | ((df['Close'] > df['Open']) & (df['Close'] <= df['Tempo_20EMA'] + box_buffer))
    df['Bear_Rejection'] = (upper_wick >= body_size * 0.45) | ((df['Close'] < df['Open']) & (df['Close'] >= df['Tempo_20EMA'] - box_buffer))

    has_velocity = df['ADX'] >= adx_threshold
    bull_structure = (df['Close'] > df['Midfield_200EMA']) & df['EMA200_Slope_Bull'] & has_velocity & (df['Plus_DI'] > df['Minus_DI'])
    bear_structure = (df['Close'] < df['Midfield_200EMA']) & df['EMA200_Slope_Bear'] & has_velocity & (df['Minus_DI'] > df['Plus_DI'])

    htf_long_ok = df['HTF_Bull'] if enforce_htf else True
    htf_short_ok = df['HTF_Bear'] if enforce_htf else True

    df['Striker_Buy'] = bull_structure & df['Bull_Pullback'] & df['Bull_Rejection'] & (df['RSI'] >= 40) & (df['RSI'] <= 62) & htf_long_ok & not_extended
    df['Striker_Sell'] = bear_structure & df['Bear_Rally'] & df['Bear_Rejection'] & (df['RSI'] >= 38) & (df['RSI'] <= 60) & htf_short_ok & not_extended

    return df

def detect_fvg_and_sweeps(df_slice):
    """Detects recent Fair Value Gaps (3-bar imbalances) and 10-bar Liquidity Sweeps."""
    fvgs = []
    bull_sweeps = []
    bear_sweeps = []
    n = len(df_slice)
    if n < 12:
        return fvgs, pd.DataFrame(), pd.DataFrame()

    highs = df_slice['High'].values
    lows = df_slice['Low'].values
    closes = df_slice['Close'].values
    idx = df_slice.index
    atr_med = float(df_slice['ATR_14'].median()) if 'ATR_14' in df_slice.columns else 0.0
    min_gap = atr_med * 0.22

    start_fvg = max(2, n - 60)
    for i in range(start_fvg, n):
        if lows[i] > highs[i - 2] and (lows[i] - highs[i - 2]) >= min_gap:
            subsequent_min = lows[i + 1:].min() if i + 1 < n else lows[i]
            if subsequent_min > highs[i - 2]:
                fvgs.append({"type": "BULL", "x0": idx[i - 1], "x1": idx[-1], "y0": float(highs[i - 2]), "y1": float(lows[i])})
        elif highs[i] < lows[i - 2] and (lows[i - 2] - highs[i]) >= min_gap:
            subsequent_max = highs[i + 1:].max() if i + 1 < n else highs[i]
            if subsequent_max < lows[i - 2]:
                fvgs.append({"type": "BEAR", "x0": idx[i - 1], "x1": idx[-1], "y0": float(highs[i]), "y1": float(lows[i - 2])})

    for i in range(10, n):
        prev_low = lows[i - 10:i].min()
        prev_high = highs[i - 10:i].max()
        if lows[i] < prev_low and closes[i] > prev_low:
            bull_sweeps.append(i)
        if highs[i] > prev_high and closes[i] < prev_high:
            bear_sweeps.append(i)

    return fvgs[-6:], df_slice.iloc[bull_sweeps], df_slice.iloc[bear_sweeps]

def evaluate_pitch_diagnostics(row, htf_bull, htf_bear, adx_min_val, max_ext_val, use_ext_val, session_ok_val, news_blocked_val, enforce_news_val, p_dec):
    """Returns exact 9-rule scorecard, missing blockers, and directional thesis for a closed bar."""
    is_bull_bias = bool(row['Close'] >= row['Midfield_200EMA'])
    ext_val = float(row['Ext_ATR'])
    ext_ok = (abs(ext_val) <= max_ext_val) if use_ext_val else True
    adx_ok = bool(row['ADX'] >= adx_min_val)
    news_ok = not (enforce_news_val and news_blocked_val)

    if is_bull_bias:
        htf_ok = bool(htf_bull)
        slope_ok = bool(row['EMA200_Slope_Bull'])
        di_ok = bool(row['Plus_DI'] > row['Minus_DI'])
        pb_ok = bool(row['Bull_Pullback'])
        rej_ok = bool(row['Bull_Rejection'])
        rsi_ok = bool(40 <= row['RSI'] <= 62)
    else:
        htf_ok = bool(htf_bear)
        slope_ok = bool(row['EMA200_Slope_Bear'])
        di_ok = bool(row['Minus_DI'] > row['Plus_DI'])
        pb_ok = bool(row['Bear_Rally'])
        rej_ok = bool(row['Bear_Rejection'])
        rsi_ok = bool(38 <= row['RSI'] <= 60)

    checks = [
        (htf_ok,        "HTF 50 EMA Anchor",   "Aligned" if htf_ok else "Opposing HTF"),
        (slope_ok,      "200 EMA Slope",       "Sloping" if slope_ok else "Flat/Counter"),
        (adx_ok,        f"ADX ≥ {adx_min_val}", f"{row['ADX']:.1f}"),
        (di_ok,         "+DI / -DI Momentum",  f"+{row['Plus_DI']:.0f}/-{row['Minus_DI']:.0f}"),
        (ext_ok,        f"Not Extended ≤{max_ext_val:.1f}ATR", f"{ext_val:+.2f} ATR"),
        (pb_ok,         "20 EMA Strike Zone",  "In Zone" if pb_ok else "Too Far"),
        (rej_ok,        "Rejection Wick/Close", "Confirmed" if rej_ok else "No Reject"),
        (rsi_ok,        "RSI Momentum Band",   f"{row['RSI']:.1f}"),
        (session_ok_val and news_ok, "Session & News", "Clear" if (session_ok_val and news_ok) else ("News Lock" if not news_ok else "Off-Hours")),
    ]

    blockers = []
    if not htf_ok:
        blockers.append("HTF 50 EMA disagrees")
    if not slope_ok:
        blockers.append("200 EMA slope flat/counter")
    if not adx_ok:
        blockers.append(f"ADX {row['ADX']:.1f} < {adx_min_val} (chop)")
    if not di_ok:
        blockers.append("DI momentum opposing bias")
    if not ext_ok:
        blockers.append(f"Extended {ext_val:+.2f} ATR from 20 EMA (no chase)")
    if not pb_ok:
        blockers.append(f"Outside 20 EMA zone ({row['Tempo_20EMA']:.{p_dec}f})")
    if not rej_ok:
        blockers.append("No rejection wick/close")
    if not rsi_ok:
        blockers.append(f"RSI {row['RSI']:.1f} out of band")
    if not session_ok_val:
        blockers.append("Off-hours liquidity")
    if not news_ok:
        blockers.append("Red-folder news shield active")

    passed_count = sum(1 for c in checks if c[0])
    return is_bull_bias, passed_count, checks, blockers

def compute_stop_distance(df, idx, is_long, is_usd_unit, pip_scale, stop_type, entry_override=None):
    row = df.iloc[idx]
    entry_price = float(entry_override) if entry_override is not None else float(row['Close'])
    min_floor = (float(row['ATR_14']) * 0.5) if is_usd_unit else (8.0 * pip_scale)

    if "Structural" in stop_type and idx >= 6:
        swing_low = float(df['Low'].iloc[idx - 5:idx].min())
        swing_high = float(df['High'].iloc[idx - 5:idx].max())
        buffer_amt = float(row['ATR_14']) * 0.3
        raw_dist = (entry_price - (swing_low - buffer_amt)) if is_long else ((swing_high + buffer_amt) - entry_price)
        return max(raw_dist, min_floor)

    return max(float(row['ATR_14']) * 1.5, min_floor)

def compute_goal_lines(df):
    try:
        dates = df.index.normalize()
        unique_days = dates.unique()
        if len(unique_days) >= 2:
            prev_day = unique_days[-2]
            prev_slice = df.loc[dates == prev_day]
            if not prev_slice.empty:
                return float(prev_slice['High'].max()), float(prev_slice['Low'].min())
    except Exception:
        pass
    look = df.tail(min(len(df), 96))
    return float(look['High'].max()), float(look['Low'].min())

def calculate_historical_performance(
    df, ticker_label, tf_label, is_usd_unit, pip_scale, p_dec, metric_label,
    rr_target, management_mode, stop_type, cooldown_bars=4, spread_penalty=0.08,
    tp1_r=0.35, use_limit=False, limit_expiry=3
):
    trades = []
    in_trade = False
    active = {}
    pending = None
    total_triggers = 0
    missed_limits = 0
    use_be = ("Move to BE" in management_mode)
    cooldown_until = -1
    mid_idx = 50 + max((len(df) - 50) // 2, 1)

    for i in range(50, len(df) - 1):
        row = df.iloc[i]

        # 1. Check pending Limit (20 EMA) order fill or expiry before managing trade
        if not in_trade and pending is not None:
            if pending['type'] == 'BUY':
                # If price already rallied to TP without pulling back to our limit, cancel
                if row['High'] >= pending['tp'] and row['Low'] > pending['entry']:
                    missed_limits += 1
                    pending = None
                elif row['Low'] <= pending['entry']:
                    in_trade = True
                    active = pending
                    active['time'] = row.name.strftime('%Y-%m-%d %H:%M')
                    pending = None
                elif i >= pending['expires_at']:
                    missed_limits += 1
                    pending = None
            else:
                if row['Low'] <= pending['tp'] and row['High'] < pending['entry']:
                    missed_limits += 1
                    pending = None
                elif row['High'] >= pending['entry']:
                    in_trade = True
                    active = pending
                    active['time'] = row.name.strftime('%Y-%m-%d %H:%M')
                    pending = None
                elif i >= pending['expires_at']:
                    missed_limits += 1
                    pending = None

        # 2. Manage open position + track Peak R (MFE)
        if in_trade:
            sd_safe = max(active['stop_dist'], 1e-9)
            if active['type'] == 'BUY':
                bar_fav_r = max((float(row['High']) - active['entry']) / sd_safe, 0.0)
                active['max_fav_r'] = max(active['max_fav_r'], bar_fav_r)
                if row['High'] >= active['tp1']:
                    active['tp1_touched'] = True
                if use_be and not active['be_triggered'] and row['High'] >= active['be_threshold']:
                    active['sl'] = active['entry']
                    active['be_triggered'] = True

                if row['Low'] <= active['sl']:
                    res = "SCRATCH" if active['be_triggered'] else "LOSS"
                    r_val = round((-spread_penalty) if active['be_triggered'] else (-1.0 - spread_penalty), 2)
                    trades.append({
                        "Match Time": active['time'], "Tactic": "BUY", "Session": active['session'],
                        "Entry": active['entry'], "Stop Loss": active['sl'], "Target": active['tp'],
                        f"Risk ({metric_label})": active['risk'], "Peak R": f"+{active['max_fav_r']:.2f} R",
                        "Result": res, "R-Return": f"{r_val:+.2f} R",
                        "r_numeric": r_val, "mfe_numeric": round(active['max_fav_r'], 2),
                        "is_recent_half": active['is_recent_half'], "tp1_touched": active['tp1_touched']
                    })
                    if res == "LOSS":
                        cooldown_until = i + cooldown_bars
                    in_trade = False
                elif row['High'] >= active['tp']:
                    active['max_fav_r'] = max(active['max_fav_r'], float(rr_target))
                    r_val = round(rr_target - spread_penalty, 2)
                    trades.append({
                        "Match Time": active['time'], "Tactic": "BUY", "Session": active['session'],
                        "Entry": active['entry'], "Stop Loss": active['sl'], "Target": active['tp'],
                        f"Risk ({metric_label})": active['risk'], "Peak R": f"+{active['max_fav_r']:.2f} R",
                        "Result": "WIN", "R-Return": f"{r_val:+.2f} R",
                        "r_numeric": r_val, "mfe_numeric": round(active['max_fav_r'], 2),
                        "is_recent_half": active['is_recent_half'], "tp1_touched": True
                    })
                    in_trade = False

            elif active['type'] == 'SELL':
                bar_fav_r = max((active['entry'] - float(row['Low'])) / sd_safe, 0.0)
                active['max_fav_r'] = max(active['max_fav_r'], bar_fav_r)
                if row['Low'] <= active['tp1']:
                    active['tp1_touched'] = True
                if use_be and not active['be_triggered'] and row['Low'] <= active['be_threshold']:
                    active['sl'] = active['entry']
                    active['be_triggered'] = True

                if row['High'] >= active['sl']:
                    res = "SCRATCH" if active['be_triggered'] else "LOSS"
                    r_val = round((-spread_penalty) if active['be_triggered'] else (-1.0 - spread_penalty), 2)
                    trades.append({
                        "Match Time": active['time'], "Tactic": "SELL", "Session": active['session'],
                        "Entry": active['entry'], "Stop Loss": active['sl'], "Target": active['tp'],
                        f"Risk ({metric_label})": active['risk'], "Peak R": f"+{active['max_fav_r']:.2f} R",
                        "Result": res, "R-Return": f"{r_val:+.2f} R",
                        "r_numeric": r_val, "mfe_numeric": round(active['max_fav_r'], 2),
                        "is_recent_half": active['is_recent_half'], "tp1_touched": active['tp1_touched']
                    })
                    if res == "LOSS":
                        cooldown_until = i + cooldown_bars
                    in_trade = False
                elif row['Low'] <= active['tp']:
                    active['max_fav_r'] = max(active['max_fav_r'], float(rr_target))
                    r_val = round(rr_target - spread_penalty, 2)
                    trades.append({
                        "Match Time": active['time'], "Tactic": "SELL", "Session": active['session'],
                        "Entry": active['entry'], "Stop Loss": active['sl'], "Target": active['tp'],
                        f"Risk ({metric_label})": active['risk'], "Peak R": f"+{active['max_fav_r']:.2f} R",
                        "Result": "WIN", "R-Return": f"{r_val:+.2f} R",
                        "r_numeric": r_val, "mfe_numeric": round(active['max_fav_r'], 2),
                        "is_recent_half": active['is_recent_half'], "tp1_touched": True
                    })
                    in_trade = False
            continue

        # 3. Evaluate new trigger if flat and no pending limit
        if pending is not None or i < cooldown_until:
            continue

        session_valid, _ = evaluate_session_timing(ticker_label, row.name, tf_label)
        if not session_valid:
            continue

        is_buy = bool(row['Striker_Buy'])
        is_sell = bool(row['Striker_Sell'])
        if not (is_buy or is_sell):
            continue

        total_triggers += 1
        entry_price = float(row['Tempo_20EMA']) if use_limit else float(row['Close'])
        stop_dist = compute_stop_distance(df, i, is_buy, is_usd_unit, pip_scale, stop_type, entry_override=entry_price)
        sl_price = (entry_price - stop_dist) if is_buy else (entry_price + stop_dist)
        tp1_price = (entry_price + (stop_dist * tp1_r)) if is_buy else (entry_price - (stop_dist * tp1_r))
        tp_price = (entry_price + (stop_dist * rr_target)) if is_buy else (entry_price - (stop_dist * rr_target))
        be_trigger_price = (entry_price + stop_dist) if is_buy else (entry_price - stop_dist)

        order_obj = {
            "time": row.name.strftime('%Y-%m-%d %H:%M'),
            "type": "BUY" if is_buy else "SELL",
            "session": get_session_bucket(row.name),
            "entry": round(entry_price, p_dec),
            "sl": round(sl_price, p_dec),
            "tp1": round(tp1_price, p_dec),
            "tp": round(tp_price, p_dec),
            "be_threshold": round(be_trigger_price, p_dec),
            "stop_dist": stop_dist,
            "be_triggered": False,
            "tp1_touched": False,
            "max_fav_r": 0.0,
            "risk": round(stop_dist / pip_scale, 1),
            "is_recent_half": (i >= mid_idx),
            "expires_at": i + limit_expiry
        }

        if use_limit:
            pending = order_obj
        else:
            in_trade = True
            active = order_obj

    if pending is not None:
        missed_limits += 1

    fill_rate = (len(trades) / total_triggers * 100.0) if total_triggers > 0 else 100.0
    meta = {
        "triggers": total_triggers,
        "filled": len(trades),
        "missed_limits": missed_limits,
        "fill_rate": fill_rate
    }
    return pd.DataFrame(trades), meta

def compute_guru_metrics(comp_df, trash_ratio=0.60):
    """Computes Micro-TP1 Win Rate and 'Trash-%-Losers' Marketing WR (audit only)."""
    total_n = len(comp_df)
    if total_n == 0:
        return 0.0, 0.0, 0, 0
    tp1_wins = int(comp_df['tp1_touched'].sum())
    guru_tp1_wr = (tp1_wins / total_n) * 100.0
    pure_losses = total_n - tp1_wins
    trashed = int(np.ceil(pure_losses * trash_ratio))
    denom_trashed = max(total_n - trashed, 1)
    guru_trashed_wr = min((tp1_wins / denom_trashed) * 100.0, 100.0)
    return guru_tp1_wr, guru_trashed_wr, tp1_wins, trashed

def scan_all_markets(roster, ltf_tf, cfg, enforce_htf, adx_threshold, pb_atr_depth, use_ext, max_ext):
    results = {}
    for label, sym in roster.items():
        df_ltf = download_ltf_ticker(sym, ltf_tf, cfg["ltf_period"])
        df_htf = download_htf_ticker(sym, cfg["htf"], cfg["htf_period"])
        if df_ltf is not None and not df_ltf.empty:
            processed = process_mtf_indicators(df_ltf, df_htf, enforce_htf, adx_threshold, pb_atr_depth, use_ext, max_ext)
            if processed is not None and len(processed) >= 5:
                results[label] = processed
    return results

market_data = scan_all_markets(
    WATCHLIST, timeframe, MTF_CONFIG[timeframe], use_htf, adx_min, pullback_atr_depth, enforce_ext_gate, max_extension_atr
)

if not market_data:
    st.error(f"⚠️ TELEMETRY OFFLINE: No market bars returned for `{timeframe}`. Switch timeframes or retry.")
    st.stop()

# =========================================================
# 10. League Table (MFE Peak R + Quant vs. Guru Audit), Auto-Bench & Radar
# =========================================================
radar_records = []
league_records = []
league_lookup = {}
benched_pitches = set()
active_buys, active_sells, forming_list = [], [], []
ticker_items = []
bull_pitch_count = 0
power_buckets = {}
oos_selected_net_r = 0.0

for label, df_item in market_data.items():
    sym = WATCHLIST[label]
    is_jpy, is_crypto, is_gold, is_usd_unit, p_dec, pip_scale, metric_label = get_asset_specs(sym)
    bt_df, bt_meta = calculate_historical_performance(
        df_item, label, timeframe, is_usd_unit, pip_scale, p_dec, metric_label,
        target_rr, trade_management, stop_model, loss_cooldown_bars, spread_r_penalty,
        tp1_r_level, use_limit_entry, limit_expiry_bars
    )
    if not bt_df.empty:
        comp = bt_df[bt_df['Result'].isin(['WIN', 'LOSS', 'SCRATCH'])]
        w_cnt = len(comp[comp['Result'] == 'WIN'])
        l_cnt = len(comp[comp['Result'] == 'LOSS'])
        b_cnt = len(comp[comp['Result'] == 'SCRATCH'])
        dec_cnt = w_cnt + l_cnt
        wr = (w_cnt / dec_cnt * 100.0) if dec_cnt > 0 else 0.0
        n_r = float(comp['r_numeric'].sum())
        avg_mfe = float(comp['mfe_numeric'].mean())
        gross_win = float(comp.loc[comp['r_numeric'] > 0, 'r_numeric'].sum())
        gross_loss = abs(float(comp.loc[comp['r_numeric'] < 0, 'r_numeric'].sum()))
        pf = (gross_win / gross_loss) if gross_loss > 0 else (9.99 if gross_win > 0 else 0.0)
        eq_s = pd.concat([pd.Series([0.0]), comp['r_numeric'].cumsum().reset_index(drop=True)], ignore_index=True)
        m_dd = float((eq_s - eq_s.cummax()).min())
        guru_tp1_wr, guru_trash_wr, tp1_cnt, _ = compute_guru_metrics(comp, guru_trash_pct / 100.0)

        first_half_r = float(comp.loc[~comp['is_recent_half'], 'r_numeric'].sum())
        second_half_r = float(comp.loc[comp['is_recent_half'], 'r_numeric'].sum())
        if first_half_r > 0:
            oos_selected_net_r += second_half_r
    else:
        w_cnt = l_cnt = b_cnt = tp1_cnt = 0
        wr = n_r = pf = m_dd = first_half_r = second_half_r = guru_tp1_wr = guru_trash_wr = avg_mfe = 0.0

    # Auto-Bench strictly follows True Quant Expectancy (never Guru WR)
    is_benched = bool(auto_bench_losers and (n_r <= 0.0 or pf < 1.0))
    if is_benched:
        benched_pitches.add(label)

    league_lookup[label] = {
        "plays": w_cnt + l_cnt + b_cnt,
        "wins": w_cnt, "be": b_cnt, "losses": l_cnt,
        "wr": wr, "pf": pf, "max_dd": m_dd, "net_r": n_r,
        "oos_r": second_half_r, "benched": is_benched,
        "guru_tp1_wr": guru_tp1_wr, "guru_trash_wr": guru_trash_wr, "tp1_cnt": tp1_cnt,
        "avg_mfe": avg_mfe, "fill_rate": bt_meta["fill_rate"]
    }
    if (w_cnt + l_cnt + b_cnt) > 0:
        row_dict = {
            "Pitch": label,
            "Roster": "🪑 BENCHED" if is_benched else "🟢 STARTING XI",
            "Plays": w_cnt + l_cnt + b_cnt,
        }
        if use_limit_entry:
            row_dict["Fill %"] = f"{bt_meta['fill_rate']:.0f}%"
        row_dict["Record (W-BE-L)"] = f"{w_cnt}W - {b_cnt}BE - {l_cnt}L"
        row_dict["True WR"] = f"{wr:.1f}%"
        row_dict["Avg Peak R"] = f"+{avg_mfe:.2f} R"
        if show_guru_audit:
            row_dict[f"🤡 TP1 ({tp1_r_level}R) WR"] = f"{guru_tp1_wr:.1f}%"
            row_dict[f"🤡 Trash-{guru_trash_pct}%L"] = f"{guru_trash_wr:.1f}%"
        row_dict["Profit Factor"] = f"{pf:.2f}"
        row_dict["Max DD"] = f"{m_dd:.2f} R"
        row_dict["Last 50% R"] = f"{second_half_r:+.2f} R"
        row_dict["Net R"] = round(n_r, 2)
        league_records.append(row_dict)

for label, df_item in market_data.items():
    live_bar = df_item.iloc[-1]
    closed_bar = df_item.iloc[-2]
    sym = WATCHLIST[label]
    is_jpy, is_crypto, is_gold, is_usd_unit, p_dec, pip_scale, metric_label = get_asset_specs(sym)
    session_ok, session_name = is_session_active(label)
    news_blocked, ev_item, ev_mins = evaluate_news_shield(sym, red_news_events, now_utc)
    shield_trip = enforce_news_shield and news_blocked
    is_benched = label in benched_pitches

    lookback = min(len(df_item) - 1, 24)
    ref_close = df_item['Close'].iloc[-1 - lookback]
    pct_chg = ((live_bar['Close'] - ref_close) / max(ref_close, 1e-9)) * 100.0
    arrow = "▲" if pct_chg >= 0 else "▼"
    chg_color = T['secondary'] if pct_chg >= 0 else T['danger']
    ticker_items.append(
        f'<span class="ticker-item"><b>{label.split()[0]}</b> {live_bar["Close"]:.{p_dec}f} '
        f'<span style="color:{chg_color};">{arrow} {pct_chg:+.2f}%</span></span>'
    )

    in_poss_tmp = bool(closed_bar['Close'] > closed_bar['Midfield_200EMA'])
    if in_poss_tmp:
        bull_pitch_count += 1

    atr_safe = max(float(closed_bar['ATR_14']), 1e-9)
    z_score = float(np.clip(((live_bar['Close'] - closed_bar['Tempo_20EMA']) / atr_safe) * 12.0 + (closed_bar['RSI'] - 50.0) * 0.45, -35, 35))
    base_c, quote_c = CURRENCY_LEGS.get(sym, (None, None))
    if base_c:
        power_buckets.setdefault(base_c, []).append(z_score)
    if quote_c and base_c not in ("XAU", "BTC"):
        power_buckets.setdefault(quote_c, []).append(-z_score)

    stop_dist_tmp = compute_stop_distance(df_item, len(df_item) - 2, in_poss_tmp, is_usd_unit, pip_scale, stop_model)
    stop_units_tmp = stop_dist_tmp / pip_scale

    c_buy = bool(closed_bar['Striker_Buy'])
    c_sell = bool(closed_bar['Striker_Sell'])
    f_buy = bool(live_bar['Striker_Buy'])
    f_sell = bool(live_bar['Striker_Sell'])
    is_ext_tmp = abs(float(closed_bar['Ext_ATR'])) > max_extension_atr

    status = "🪑 BENCHED" if is_benched else ("🚫 EXTENDED" if (enforce_ext_gate and is_ext_tmp) else "STANDBY")
    if not is_benched:
        if c_buy:
            if shield_trip:
                status = "🚨 BUY (NEWS LOCK)"
            elif session_ok:
                status = "🟢 BUY LOCK"
                active_buys.append(label)
            else:
                status = "⏸️ BUY (OFF-HRS)"
        elif c_sell:
            if shield_trip:
                status = "🚨 SELL (NEWS LOCK)"
            elif session_ok:
                status = "🔴 SELL LOCK"
                active_sells.append(label)
            else:
                status = "⏸️ SELL (OFF-HRS)"
        elif (f_buy or f_sell) and session_ok and not shield_trip:
            status = "🟡 BUY FORMING" if f_buy else "🟡 SELL FORMING"
            forming_list.append(label)

    htf_state = "🟢 BULL" if bool(closed_bar.get('HTF_Bull', False)) else "🔴 BEAR"
    sl_display = f"${stop_units_tmp:.1f} USD" if is_usd_unit else f"{stop_units_tmp:.1f} Pips"
    news_col = f"🚨 {ev_item['country']} ({int(ev_mins)}m)" if news_blocked and ev_item else "🟢 CLEAR"

    radar_records.append({
        "Instrument": label,
        "Signal": status,
        f"{htf_tf.upper()} Anchor": htf_state,
        "20 EMA Dist": f"{closed_bar['Ext_ATR']:+.2f} ATR",
        "News Shield": news_col,
        "Session": session_name if session_ok else "LOW VOL",
        "Live Price": f"{live_bar['Close']:.{p_dec}f}",
        "ADX": f"{closed_bar['ADX']:.1f}",
        "Defensive SL": sl_display
    })

locked_legs = {}
for lbl in active_buys + active_sells:
    b_c, q_c = CURRENCY_LEGS.get(WATCHLIST[lbl], (None, None))
    for leg in [b_c, q_c]:
        if leg and leg not in ("XAU", "BTC"):
            locked_legs.setdefault(leg, []).append(lbl)
correlated_warnings = [f"{leg} ({', '.join(pairs)})" for leg, pairs in locked_legs.items() if len(pairs) >= 2]
active_roster_count = len(market_data) - len(benched_pitches)

# =========================================================
# 11. Top Strip: Ticker Tape, Header, Clocks, Breadth & Zero-Drain Voice
# =========================================================
ticker_html = "".join(ticker_items)
st.markdown(f"""
<div class="ticker-wrap">
<div class="ticker-track">{ticker_html}{ticker_html}</div>
</div>
""", unsafe_allow_html=True)

kz_status = get_killzone_countdown(now_est)
st.markdown(f"""
<div class="hud-header">
<div>
<div class="hud-title">⚡ TACTICAL WAR ROOM // MISSION CONTROL</div>
<div class="hud-sub">
<span class="live-dot"></span>TELEMETRY ONLINE &nbsp;|&nbsp;
PITCH CLOCK: {now_est.strftime('%H:%M:%S EST')} &nbsp;|&nbsp;
PRIMARY: {timeframe.upper()} ({order_badge}) &nbsp;|&nbsp;
ACTIVE XI: {active_roster_count}/{len(market_data)} &nbsp;|&nbsp;
{kz_status}
</div>
</div>
<div style="display:flex; gap:8px; flex-wrap:wrap; align-items:center;">
<span class="hud-chip" style="background: rgba({T['secondary_rgb']}, 0.14); color: {T['secondary']}; border: 1px solid {T['secondary']};">
OPERATOR: {safe_op_html} // CLEARANCE ALPHA
</span>
<span class="hud-chip" style="background: rgba({T['primary_rgb']}, 0.14); color: {T['primary']}; border: 1px solid {T['primary']};">
HUD v6.3
</span>
</div>
</div>
""", unsafe_allow_html=True)

fx_weekend = is_fx_weekend(now_est)
clock_defs = [
    ("SYDNEY", "Australia/Sydney", 8, 17),
    ("TOKYO", "Asia/Tokyo", 9, 18),
    ("LONDON", "Europe/London", 8, 17),
    ("NEW YORK", "America/New_York", 8, 17)
]
clock_pods_html = []
for city, tz_name, open_h, close_h in clock_defs:
    local_dt = datetime.now(pytz.timezone(tz_name))
    is_open = (not fx_weekend) and (open_h <= local_dt.hour < close_h)
    dot = '<span class="live-dot"></span>' if is_open else '<span class="dead-dot"></span>'
    badge_txt = "OPEN" if is_open else ("WKND" if fx_weekend else "CLOSED")
    badge_col = T['secondary'] if is_open else "#64748b"
    clock_pods_html.append(
        f'<div class="clock-pod">'
        f'<div><div class="clock-city">{dot}{city}</div><div class="clock-time">{local_dt.strftime("%H:%M")}</div></div>'
        f'<span style="font-family:\'JetBrains Mono\',monospace; font-size:0.72rem; font-weight:700; color:{badge_col};">{badge_txt}</span>'
        f'</div>'
    )
st.markdown(f'<div class="clock-grid">{"".join(clock_pods_html)}</div>', unsafe_allow_html=True)

total_pitches = max(len(market_data), 1)
bull_pct = int(round((bull_pitch_count / total_pitches) * 100))
bear_pct = 100 - bull_pct

power_ranked = sorted(
    [(cur, float(np.mean(vals))) for cur, vals in power_buckets.items()],
    key=lambda x: x[1],
    reverse=True
)
power_pills = []
for cur, score in power_ranked:
    if score >= 3.0:
        bg, fg = f"rgba({T['secondary_rgb']}, 0.16)", T['secondary']
    elif score <= -3.0:
        bg, fg = f"rgba({T['danger_rgb']}, 0.16)", T['danger']
    else:
        bg, fg = "rgba(148, 163, 184, 0.14)", "#cbd5e1"
    power_pills.append(
        f'<span class="pwr-pill" style="background:{bg}; color:{fg}; border:1px solid {fg};">{cur} {score:+.1f}</span>'
    )

next_red_ev, next_red_mins = get_global_next_red_news(red_news_events, now_utc)
if next_red_ev is not None:
    if next_red_mins <= 45:
        news_kernel_txt = f"🚨 IMPACT IMMINENT ({int(next_red_mins)}m): [{next_red_ev['country']}] {html.escape(next_red_ev['title'])}"
        news_kernel_cls = "kernel-line-red"
    else:
        hrs_n = int(next_red_mins // 60)
        mins_n = int(next_red_mins % 60)
        news_kernel_txt = f"NEXT RED-FOLDER ({hrs_n}h {mins_n}m): [{next_red_ev['country']}] {html.escape(next_red_ev['title'])}"
        news_kernel_cls = "kernel-line-pri"
else:
    news_kernel_txt = f"NEWS SHIELD: {news_feed_status} // NO IMMINENT HIGH-IMPACT DROPS"
    news_kernel_cls = "kernel-line-ok"

col_meta_l, col_meta_r = st.columns([1.12, 1.0])
with col_meta_l:
    st.markdown(f"""
<div class="hud-card">
<div style="display:flex; justify-content:space-between; font-family:'Orbitron',sans-serif; font-size:0.72rem; letter-spacing:0.1em;">
<span style="color:{T['secondary']};">⚽ BULL POSSESSION: {bull_pct}% ({bull_pitch_count}/{total_pitches})</span>
<span style="color:{T['danger']};">BEAR DEFENSIVE: {bear_pct}%</span>
</div>
<div class="poss-bar-outer"><div class="poss-bar-fill" style="width:{bull_pct}%;"></div></div>
<div style="font-family:'Orbitron',sans-serif; font-size:0.68rem; color:{T['label']}; letter-spacing:0.12em; margin-top:10px;">
LIVE CURRENCY &amp; ASSET POWER RANKING
</div>
<div style="margin-top:4px;">{"".join(power_pills)}</div>
</div>
""", unsafe_allow_html=True)

with col_meta_r:
    lock_summary = f"{len(active_buys)} BUY / {len(active_sells)} SELL CONFIRMED" if (active_buys or active_sells) else (
        f"{len(forming_list)} FORMING // AWAIT CLOSE" if forming_list else "0 ACTIVE LOCKS // PATIENT POSSESSION"
    )
    corr_line = f"EXPOSURE WARNING: STACKED {', '.join(correlated_warnings)}" if correlated_warnings else "EXPOSURE GUARD: CLEAN // NO CORRELATED STACKS"
    corr_cls = "kernel-line-warn" if correlated_warnings else "kernel-line-ok"
    bench_txt = f"AUTO-BENCH ON ({len(benched_pitches)} BENCHED)" if auto_bench_losers else "FULL ROSTER ACTIVE"
    st.markdown(f"""
<div class="kernel-console">
<div><span class="kernel-line-pri">[SYS // {now_est.strftime('%H:%M:%S EST')}]</span> AUTH VERIFIED &gt; OPERATOR <b>{safe_op_html}</b></div>
<div><span class="kernel-line-ok">[MTF // SYNC #{refresh_cycle:03d}]</span> {timeframe.upper()} + {htf_tf.upper()} 50 EMA &gt; {bench_txt}</div>
<div><span class="{news_kernel_cls}">[NEWS // SHIELD]</span> {news_kernel_txt}</div>
<div><span class="kernel-line-pri">[RADAR // LOCKS]</span> {lock_summary} &gt; {order_badge}</div>
<div><span class="{corr_cls}">[RISK // GUARD]</span> {corr_line}</div>
</div>
""", unsafe_allow_html=True)

# --- Zero-Drain Dual-Dialect Voice Briefing ---
is_patois = "Jamaican" in voice_dialect

if is_patois:
    if active_buys or active_sells:
        sig_parts = []
        if active_buys:
            sig_parts.append(f"Wi have confirmed buy lock pon {', '.join(active_buys)}")
        if active_sells:
            sig_parts.append(f"Wi have confirmed sell lock pon {', '.join(active_sells)}")
        status_line = ". ".join(sig_parts) + ". Check di levels dem before yuh strike."
    elif forming_list:
        status_line = f"Heads up, setup a form pon {', '.join(forming_list)}. Wait fi di candle close."
    else:
        status_line = "Di radar clean right now. Hold di ball, nuh rush no play."

    news_voice_line = ""
    if next_red_ev is not None and next_red_mins <= 60:
        news_voice_line = f" Watch out, heavy {next_red_ev['country']} news, {next_red_ev['title']}, a drop inna {max(int(next_red_mins), 0)} minutes."

    welcome_script = (
        f"Wah gwaan {operator_name}, big up yuhself. Welcome back to di Tactical War Room. "
        f"Telemetry live pon di {timeframe} pitch, locked in wid di {htf_tf} macro trend. "
        f"Right now {active_roster_count} winning pitches active and di market a run {bull_pct} percent bullish. "
        f"{status_line}{news_voice_line}"
    )
else:
    if active_buys or active_sells:
        sig_parts = []
        if active_buys:
            sig_parts.append(f"Confirmed buy lock on {', '.join(active_buys)}")
        if active_sells:
            sig_parts.append(f"Confirmed sell lock on {', '.join(active_sells)}")
        status_line = ". ".join(sig_parts) + ". Verify risk parameters before execution."
    elif forming_list:
        status_line = f"Setup forming on {', '.join(forming_list)}. Stand by for candle close confirmation."
    else:
        status_line = "Radar sweep is clean. Standing by in patient possession."

    news_voice_line = ""
    if next_red_ev is not None and next_red_mins <= 60:
        news_voice_line = f" Caution: high-impact {next_red_ev['country']} news, {next_red_ev['title']}, drops in {max(int(next_red_mins), 0)} minutes."

    welcome_script = (
        f"Clearance verified. Welcome back to the Tactical War Room, {operator_name}. "
        f"Multi-timeframe telemetry is live on the {timeframe} pitch, anchored to the {htf_tf} macro trend. "
        f"{active_roster_count} active instruments are cleared, with market possession at {bull_pct} percent bullish. "
        f"{status_line}{news_voice_line}"
    )

el_api_key = get_secret_safe("ELEVENLABS_API_KEY")
if is_patois:
    active_voice_id = get_secret_safe("ELEVENLABS_VOICE_ID_JM") or get_secret_safe("ELEVENLABS_VOICE_ID")
else:
    active_voice_id = get_secret_safe("ELEVENLABS_VOICE_ID_EN")

@st.cache_data(ttl=1800)
def synthesize_elevenlabs_b64(text_payload, api_key, voice_id):
    if not (api_key and voice_id):
        return ""
    try:
        r = requests.post(
            f"https://api.elevenlabs.io/v1/text-to-speech/{voice_id}",
            headers={"xi-api-key": api_key, "Content-Type": "application/json", "Accept": "audio/mpeg"},
            json={
                "text": text_payload,
                "model_id": "eleven_multilingual_v2",
                "voice_settings": {"stability": 0.45, "similarity_boost": 0.80, "style": 0.35}
            },
            timeout=15
        )
        if r.status_code == 200 and r.content:
            return base64.b64encode(r.content).decode("utf-8")
    except Exception:
        pass
    return ""

has_studio_voice = bool(el_api_key and active_voice_id)
with st.sidebar:
    st.write("---")
    if is_patois:
        btn_lbl = "🔊 🇯🇲 STUDIO JAMAICAN BRIEFING" if has_studio_voice else "🔊 🇯🇲 PATOIS BRIEFING"
    else:
        btn_lbl = "🔊 🇺🇸 STUDIO ENGLISH BRIEFING" if has_studio_voice else "🔊 🇺🇸 ENGLISH BRIEFING"

    if st.button(btn_lbl, use_container_width=True, key="trigger_welcome_btn"):
        st.session_state.welcome_synth_requested = True

if st.session_state.get("welcome_synth_requested", False):
    st.session_state.welcome_synth_requested = False
    st.session_state.welcome_audio_b64 = (
        synthesize_elevenlabs_b64(welcome_script, el_api_key, active_voice_id)
        if has_studio_voice else ""
    )
    st.session_state.welcome_autoplay = True

if st.session_state.get("welcome_autoplay", False):
    st.session_state.welcome_autoplay = False
    safe_voice_json = json.dumps(welcome_script)
    w_audio_b64 = st.session_state.get("welcome_audio_b64", "")
    has_live_lock = bool(active_buys or active_sells)
    with st.sidebar:
        components.html(f"""
        <script>
            const message = {safe_voice_json};
            const audioB64 = "{w_audio_b64}";
            const isPatois = {"true" if is_patois else "false"};
            const hasLock = {"true" if has_live_lock else "false"};

            function playSynthFX(withSonar) {{
                try {{
                    const AudioCtx = window.AudioContext || window.webkitAudioContext;
                    if (!AudioCtx) return;
                    const ctx = new AudioCtx();
                    const now = ctx.currentTime;
                    const osc = ctx.createOscillator();
                    const gain = ctx.createGain();
                    osc.type = 'triangle';
                    osc.frequency.setValueAtTime(110, now);
                    osc.frequency.exponentialRampToValueAtTime(280, now + 0.28);
                    gain.gain.setValueAtTime(0.001, now);
                    gain.gain.exponentialRampToValueAtTime(0.09, now + 0.08);
                    gain.gain.exponentialRampToValueAtTime(0.0001, now + 0.42);
                    osc.connect(gain); gain.connect(ctx.destination);
                    osc.start(now); osc.stop(now + 0.45);
                    if (withSonar) {{
                        const ping = ctx.createOscillator();
                        const pGain = ctx.createGain();
                        ping.type = 'sine';
                        ping.frequency.setValueAtTime(1320, now + 0.18);
                        pGain.gain.setValueAtTime(0.001, now + 0.18);
                        pGain.gain.exponentialRampToValueAtTime(0.11, now + 0.21);
                        pGain.gain.exponentialRampToValueAtTime(0.0001, now + 0.72);
                        ping.connect(pGain); pGain.connect(ctx.destination);
                        ping.start(now + 0.18); ping.stop(now + 0.75);
                    }}
                }} catch (e) {{}}
            }}

            function speakNow() {{
                playSynthFX(hasLock);
                if (audioB64) {{
                    const a = new Audio("data:audio/mpeg;base64," + audioB64);
                    a.play().catch(() => {{}});
                    return;
                }}
                if (!('speechSynthesis' in window)) return;
                window.speechSynthesis.cancel();
                const utter = new SpeechSynthesisUtterance(message);
                const voices = window.speechSynthesis.getVoices();
                let preferred = null;
                if (isPatois) {{
                    preferred = voices.find(v => /en[-_]JM/i.test(v.lang))
                        || voices.find(v => /en[-_]GB/i.test(v.lang) && /Male|Daniel|Ryan|George/i.test(v.name))
                        || voices.find(v => /en[-_]GB/i.test(v.lang))
                        || voices.find(v => v.lang && v.lang.startsWith('en'));
                    utter.rate = 0.93; utter.pitch = 0.84;
                }} else {{
                    preferred = voices.find(v => /Google US English|Microsoft Guy|Microsoft Aria|Samantha|Alex/i.test(v.name))
                        || voices.find(v => /en[-_]US/i.test(v.lang))
                        || voices.find(v => v.lang && v.lang.startsWith('en'));
                    utter.rate = 1.02; utter.pitch = 0.92;
                }}
                if (preferred) utter.voice = preferred;
                window.speechSynthesis.speak(utter);
            }}

            if (audioB64 || (window.speechSynthesis && window.speechSynthesis.getVoices().length > 0)) {{
                speakNow();
            }} else if (window.speechSynthesis) {{
                window.speechSynthesis.onvoiceschanged = () => speakNow();
            }}
        </script>
        """, height=0)

# --- Live Lock Banners, Radar Table, League Table & News Shield ---
if active_buys or active_sells:
    alert_parts = []
    if active_buys:
        alert_parts.append(f"🟢 **CONFIRMED BUY LOCK:** {', '.join(active_buys)}")
    if active_sells:
        alert_parts.append(f"🔴 **CONFIRMED SELL LOCK:** {', '.join(active_sells)}")
    st.success(" &nbsp;|&nbsp; ".join(alert_parts))
    if correlated_warnings:
        st.warning(f"⚠️ **CORRELATED EXPOSURE GUARD:** Stacked signals on {', '.join(correlated_warnings)} — halve risk size if taking both.")
elif forming_list:
    st.warning(f"🟡 **SETUP FORMING (UNCLOSED BAR):** {', '.join(forming_list)} — Await `{timeframe.upper()}` candle close before entry.")
else:
    st.info(
        f"🛰️ **RADAR SWEEP CLEAN:** Scanning {active_roster_count} active pitches for closed `{timeframe.upper()}` "
        f"20 EMA rejection + `{htf_tf.upper()}` anchor + directional DI."
    )

with st.expander("📡 ALL-PITCH RADAR MATRIX (CLOSED-BAR SYNCED)", expanded=True):
    radar_df = pd.DataFrame(radar_records)
    if not radar_df.empty:
        def rank_signal(s):
            if "LOCK" in s and "NEWS" not in s:
                return 0
            if "FORMING" in s:
                return 1
            if "🚨" in s or "⏸️" in s:
                return 2
            if "EXTENDED" in s:
                return 3
            if "BENCHED" in s:
                return 5
            return 4
        radar_df['Rank'] = radar_df['Signal'].apply(rank_signal)
        radar_df = radar_df.sort_values(by=['Rank', 'Instrument']).drop(columns=['Rank'])
        st.dataframe(radar_df, use_container_width=True, hide_index=True)

tab_col1, tab_col2 = st.columns([1.50, 0.85])
with tab_col1:
    with st.expander(f"🏆 LEAGUE TABLE // QUANT EXPECTANCY {'vs. GURU AUDIT ' if show_guru_audit else ''}({timeframe.upper()} · {order_badge})", expanded=True):
        if league_records:
            lg_df = pd.DataFrame(league_records).sort_values(by="Net R", ascending=False)
            active_net_r = sum(v["net_r"] for v in league_lookup.values() if not v["benched"])
            total_net_r = sum(v["net_r"] for v in league_lookup.values())
            st.caption(
                f"STARTING XI NET: {active_net_r:+.2f} R  |  OOS FORWARD (LAST 50%): {oos_selected_net_r:+.2f} R  |  "
                f"FULL BOARD: {total_net_r:+.2f} R  |  SPREAD: -{spread_r_penalty:.2f}R/trade"
            )
            lg_df["Net R"] = lg_df["Net R"].apply(lambda x: f"{x:+.2f} R")
            st.dataframe(lg_df, use_container_width=True, hide_index=True)
        else:
            st.caption("No filled plays recorded on this timeframe window under current order settings.")

with tab_col2:
    with st.expander(f"🚨 RED-FOLDER ECONOMIC SHIELD ({len(red_news_events)} EVENTS THIS WEEK)", expanded=False):
        if red_news_events:
            news_rows = [{
                "CCY": e["country"],
                "Time (EST)": e["time_est"],
                "Event": e["title"],
                "Forecast": e["forecast"],
                "Prev": e["previous"]
            } for e in red_news_events[:12]]
            st.dataframe(pd.DataFrame(news_rows), use_container_width=True, hide_index=True)
        else:
            st.caption(f"Calendar feed status: {news_feed_status}. Verify major USD/EUR/GBP releases before entry.")

st.write("---")

# =========================================================
# 12. Pitch Focus, 6-TF Flow Strip, 3-TF Scorecard, Blocker Diagnosis & Ticket
# =========================================================
pitch_options = list(market_data.keys())
if "selected_pitch_key" not in st.session_state or st.session_state.selected_pitch_key not in pitch_options:
    best_pitch = max(pitch_options, key=lambda p: league_lookup.get(p, {}).get("net_r", -999))
    st.session_state.selected_pitch_key = best_pitch

selected_label = st.selectbox("🎯 SELECT PITCH TELEMETRY:", pitch_options, key="selected_pitch_key")

df = market_data[selected_label]
pair = WATCHLIST[selected_label]
latest = df.iloc[-1]
closed_row = df.iloc[-2]
session_ok, session_name = is_session_active(selected_label)
sel_news_blocked, sel_news_ev, sel_news_mins = evaluate_news_shield(pair, red_news_events, now_utc)
sel_shield_trip = enforce_news_shield and sel_news_blocked
sel_benched = selected_label in benched_pitches
sel_stats = league_lookup.get(
    selected_label,
    {"plays": 0, "wr": 0.0, "pf": 0.0, "net_r": 0.0, "max_dd": 0.0, "guru_tp1_wr": 0.0, "guru_trash_wr": 0.0, "avg_mfe": 0.0, "fill_rate": 100.0}
)

is_jpy, is_crypto, is_gold, is_usd_unit, p_dec, pip_scale, metric_label = get_asset_specs(pair)
in_possession = bool(closed_row['Close'] > closed_row['Midfield_200EMA'])
htf_is_bull = bool(closed_row.get('HTF_Bull', False))
htf_is_bear = bool(closed_row.get('HTF_Bear', False))
pdh_val, pdl_val = compute_goal_lines(df)

confirmed_buy = bool(closed_row['Striker_Buy'])
confirmed_sell = bool(closed_row['Striker_Sell'])
forming_buy = bool(latest['Striker_Buy'])
forming_sell = bool(latest['Striker_Sell'])

bias_bull_diag, passed_9, checks_9, blockers_9 = evaluate_pitch_diagnostics(
    closed_row, htf_is_bull, htf_is_bear, adx_min, max_extension_atr,
    enforce_ext_gate, session_ok, sel_news_blocked, enforce_news_shield, p_dec
)

struct_slice = df.iloc[max(0, len(df) - 26):len(df) - 1]
swing_support = float(struct_slice['Low'].min())
swing_resist = float(struct_slice['High'].max())
struct_range = max(swing_resist - swing_support, float(closed_row['ATR_14']), 1e-6)
price_loc_pct = float(np.clip(((float(latest['Close']) - swing_support) / struct_range) * 100.0, 2.0, 98.0))

if bias_bull_diag:
    inval_px = min(float(closed_row['Midfield_200EMA']), swing_support)
    inval_text = f"CHANGES IF: {timeframe.upper()} close below {inval_px:.{p_dec}f} invalidates bullish continuation."
else:
    inval_px = max(float(closed_row['Midfield_200EMA']), swing_resist)
    inval_text = f"CHANGES IF: {timeframe.upper()} close above {inval_px:.{p_dec}f} invalidates bearish continuation."

ref_idx = (len(df) - 2) if (confirmed_buy or confirmed_sell) else (len(df) - 1)
pine_is_long = True if (confirmed_buy or (not confirmed_sell and forming_buy)) else (
    False if (confirmed_sell or forming_sell) else in_possession
)
if use_limit_entry:
    pine_entry = float(closed_row['Tempo_20EMA'])
else:
    pine_entry = float(closed_row['Close']) if (confirmed_buy or confirmed_sell) else float(latest['Close'])

stop_distance_price = compute_stop_distance(df, ref_idx, pine_is_long, is_usd_unit, pip_scale, stop_model, entry_override=pine_entry)
stop_metric = stop_distance_price / pip_scale
entry_band_half = float(closed_row['ATR_14']) * 0.12
entry_band_lo = pine_entry - entry_band_half
entry_band_hi = pine_entry + entry_band_half

tp_mult = float(target_rr)
pine_sl = (pine_entry - stop_distance_price) if pine_is_long else (pine_entry + stop_distance_price)
pine_tp1 = (pine_entry + stop_distance_price * tp1_r_level) if pine_is_long else (pine_entry - stop_distance_price * tp1_r_level)
pine_tp2 = (pine_entry + stop_distance_price * tp_mult) if pine_is_long else (pine_entry - stop_distance_price * tp_mult)
pine_tp3 = (pine_entry + stop_distance_price * tp3_r_level) if pine_is_long else (pine_entry - stop_distance_price * tp3_r_level)
pine_dir_txt = "LONG" if pine_is_long else "SHORT"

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
status_color = T['secondary'] if in_possession else T['danger']
status_text = "POSSESSION // ATTACKING" if in_possession else "DEFENDING // COUNTER"
htf_badge_color = T['secondary'] if htf_is_bull else T['danger']
htf_badge_rgb = T['secondary_rgb'] if htf_is_bull else T['danger_rgb']
htf_badge_txt = "BULLISH" if htf_is_bull else "BEARISH"
roster_chip_html = (
    f'<span class="hud-chip" style="background: rgba(250, 204, 21, 0.14); color: {T["warn"]}; border: 1px solid {T["warn"]};">🪑 AUTO-BENCHED</span>'
    if sel_benched else
    f'<span class="hud-chip" style="background: rgba({T["secondary_rgb"]}, 0.12); color: {T["secondary"]}; border: 1px solid {T["secondary"]};">🟢 STARTING XI</span>'
)

st.markdown(f"""
<div style="display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: 10px; margin-bottom: 0.75rem;">
<h2 style="margin: 0; font-size: 1.38rem; color: #f8fafc;">
PITCH FOCUS: <span style="color:{T['primary']};">{selected_label}</span>
<span style="font-size: 0.85rem; color: #64748b;">[{timeframe.upper()} · {passed_9}/9 CONFIRMED · AVG PEAK +{sel_stats['avg_mfe']:.2f}R]</span>
</h2>
<div style="display: flex; gap: 8px; flex-wrap: wrap;">
{roster_chip_html}
<span class="hud-chip" style="background: rgba({htf_badge_rgb}, 0.12); color: {htf_badge_color}; border: 1px solid {htf_badge_color};">
MACRO {htf_tf.upper()}: {htf_badge_txt}
</span>
<span class="hud-chip" style="background: rgba({T['secondary_rgb'] if in_possession else T['danger_rgb']}, 0.12); color: {status_color}; border: 1px solid {status_color};">
{status_text}
</span>
</div>
</div>
""", unsafe_allow_html=True)

# --- 6-Timeframe Flow Strip ---
flow_frames_cache = {}
flow_pods_html = []
for tf_lbl, tf_code, tf_per in FLOW_TIMEFRAMES:
    if tf_code == timeframe:
        raw_f = df
    else:
        raw_f = download_ltf_ticker(pair, tf_code, tf_per) if tf_code in ("5m", "15m") else download_htf_ticker(pair, tf_code, tf_per)
    if raw_f is not None and len(raw_f) >= 50:
        f_close = float(raw_f['Close'].iloc[-2])
        f_e20 = float(raw_f['Close'].ewm(span=20, adjust=False).mean().iloc[-2])
        f_e50 = float(raw_f['Close'].ewm(span=50, adjust=False).mean().iloc[-2])
        flow_frames_cache[tf_code] = raw_f
        if f_close > f_e20 and f_close > f_e50:
            fl_txt, fl_col = "🟢 BULL", T['secondary']
        elif f_close < f_e20 and f_close < f_e50:
            fl_txt, fl_col = "🔴 BEAR", T['danger']
        else:
            fl_txt, fl_col = "⚪ MIXED", "#94a3b8"
    else:
        fl_txt, fl_col = "— N/A", "#64748b"

    active_ring = f"border-color: {T['primary']}; box-shadow: 0 0 12px rgba({T['primary_rgb']}, 0.28);" if tf_code == timeframe else ""
    flow_pods_html.append(
        f'<div class="flow-pod" style="{active_ring}">'
        f'<div class="flow-tf">{tf_lbl}</div>'
        f'<div class="flow-state" style="color:{fl_col};">{fl_txt}</div>'
        f'</div>'
    )
st.markdown(f'<div class="flow-grid">{"".join(flow_pods_html)}</div>', unsafe_allow_html=True)

c1, c2, c3, c4 = st.columns(4)
c1.metric("Live Market Price", price_fmt, delta=f"{closed_row['Ext_ATR']:+.2f} ATR vs 20 EMA")
c2.metric("ADX Velocity (Closed)", f"{closed_row['ADX']:.1f}", delta=f"+DI {closed_row['Plus_DI']:.0f} / -DI {closed_row['Minus_DI']:.0f}")
c3.metric("Defensive Stop", f"{stop_metric:.1f} {metric_label}", f"TP1 +{stop_metric*tp1_r_level:.1f} | TP2 +{stop_metric*target_rr:.1f}")
c4.metric(f"Strict Size ({risk_pct*100:.1f}%)", sizing_label, f"Margin: ${required_margin:,.2f}")

# --- Squad Alignment + Support/Resistance Structure Band ---
fan_is_bull = bool(closed_row['Tempo_20EMA'] > closed_row['Midfield_200EMA'])
di_is_bull = bool(closed_row['Plus_DI'] > closed_row['Minus_DI'])
dist_to_pdh = (pdh_val - latest['Close']) / pip_scale
dist_to_pdl = (latest['Close'] - pdl_val) / pip_scale
ext_now = float(closed_row['Ext_ATR'])
ext_col = T['danger'] if abs(ext_now) > max_extension_atr else T['secondary']
news_tile_txt = f"🚨 LOCKED ({int(sel_news_mins)}m)" if sel_news_blocked and sel_news_ev else "🟢 CLEAR"
news_tile_col = T['danger'] if sel_news_blocked else T['secondary']

st.markdown(f"""
<div class="squad-grid">
<div class="squad-tile"><div class="squad-lbl">EMA Fan (20 vs 200)</div><div class="squad-val" style="color:{T['secondary'] if fan_is_bull else T['danger']};">{'BULL STACK' if fan_is_bull else 'BEAR STACK'}</div></div>
<div class="squad-tile"><div class="squad-lbl">DI Momentum</div><div class="squad-val" style="color:{T['secondary'] if di_is_bull else T['danger']};">{'+DI DOMINANT' if di_is_bull else '-DI DOMINANT'}</div></div>
<div class="squad-tile"><div class="squad-lbl">Extension Gate</div><div class="squad-val" style="color:{ext_col};">{ext_now:+.2f} ATR ({'EXTENDED' if abs(ext_now) > max_extension_atr else 'CONTROLLED'})</div></div>
<div class="squad-tile"><div class="squad-lbl">Goal Lines (PDH / PDL)</div><div class="squad-val" style="color:{T['primary']};">+{dist_to_pdh:.1f} / -{dist_to_pdl:.1f} {metric_label}</div></div>
<div class="squad-tile"><div class="squad-lbl">Red-Folder Shield</div><div class="squad-val" style="color:{news_tile_col};">{news_tile_txt}</div></div>
</div>
<div class="hud-card" style="padding:10px 16px; margin-bottom:12px;">
<div style="display:flex; justify-content:space-between; font-family:'JetBrains Mono',monospace; font-size:0.74rem;">
<span style="color:{T['secondary']};">SUPPORT BAND: <b>{swing_support:.{p_dec}f}</b></span>
<span style="color:{T['primary']};">STRUCTURE LOCATION: <b>{price_loc_pct:.0f}%</b> ({'NEAR SUPPORT' if price_loc_pct < 30 else ('NEAR RESISTANCE' if price_loc_pct > 70 else 'MID-RANGE')})</span>
<span style="color:{T['danger']};">RESISTANCE BAND: <b>{swing_resist:.{p_dec}f}</b></span>
</div>
<div class="struct-bar-wrap"><div class="struct-dot" style="left:{price_loc_pct:.1f}%;"></div></div>
</div>
""", unsafe_allow_html=True)

# --- 3-Column Tactical Row: Directive Ticket + Blockers | Spider Radar | DEFCON Gauge ---
col_dir, col_spider, col_defcon = st.columns([1.50, 0.92, 0.88])

mgmt_note = "PURE TARGET/STOP (NO BREAKEVEN)" if "No Breakeven" in trade_management else f"RATCHET TO BE AT +1.0R ({stop_metric:.1f} {metric_label})"

bias_bull = in_possession
sc_fan = 100.0 if (fan_is_bull == bias_bull) else 35.0
sc_htf = 100.0 if (htf_is_bull == bias_bull) else 25.0
sc_adx = float(np.clip((float(closed_row['ADX']) / max(adx_min * 1.6, 1.0)) * 100.0, 10.0, 100.0))
di_spread = (float(closed_row['Plus_DI']) - float(closed_row['Minus_DI'])) if bias_bull else (float(closed_row['Minus_DI']) - float(closed_row['Plus_DI']))
sc_di = float(np.clip(50.0 + di_spread * 3.0, 10.0, 100.0))
sc_sess = 100.0 if session_ok else 25.0
sc_news = 10.0 if sel_news_blocked else 100.0
radar_vals = [sc_fan, sc_htf, sc_adx, sc_di, sc_sess, sc_news]
radar_cats = ["Trend Fan", "HTF Macro", "ADX Vel.", "DI Dom.", "Session", "News Clr"]
avg_confluence = float(np.mean(radar_vals))

with col_dir:
    if sel_shield_trip and sel_news_ev:
        st.markdown(f"""
<div class="directive-box" style="background: linear-gradient(135deg, rgba({T['danger_rgb']}, 0.18), rgba(15, 5, 10, 0.94)); border: 1px solid {T['danger']}; border-left: 5px solid {T['danger']};">
<div style="font-family:'Orbitron',sans-serif; font-size:0.95rem; font-weight:900; color:{T['danger']}; letter-spacing:0.1em;">
🚨 NO TRADE // RED-FOLDER NEWS SHIELD ACTIVE
</div>
<div style="font-family:'JetBrains Mono',monospace; font-size:0.78rem; color:#e2e8f0; margin-top:8px; line-height:1.6;">
EVENT: <b>[{sel_news_ev['country']}] {html.escape(sel_news_ev['title'])}</b> ({sel_news_ev['time_est']})<br>
WINDOW: {int(sel_news_mins)}m from release — High-volatility whip risk. Wait for post-release structure.
</div>
<div class="inval-strip">⚠️ {inval_text}</div>
</div>
""", unsafe_allow_html=True)

    elif sel_benched and (confirmed_buy or confirmed_sell):
        st.markdown(f"""
<div class="directive-box" style="background: rgba(30, 22, 5, 0.85); border: 1px solid {T['warn']}; border-left: 5px solid {T['warn']};">
<div style="font-family:'Orbitron',sans-serif; font-size:0.92rem; font-weight:900; color:{T['warn']}; letter-spacing:0.1em;">
🪑 NO TRADE // PITCH AUTO-BENCHED BY QUANT FILTER
</div>
<div style="font-family:'JetBrains Mono',monospace; font-size:0.78rem; color:#cbd5e1; margin-top:8px; line-height:1.55;">
{selected_label} True Quant Net R is <b>{sel_stats['net_r']:+.2f} R</b> (PF {sel_stats['pf']:.2f}, Avg Peak +{sel_stats['avg_mfe']:.2f}R).<br>
Uncheck <b>Auto-Bench Negative-R Pitches</b> in the Command Deck to override.
</div>
<div class="inval-strip">⚠️ {inval_text}</div>
</div>
""", unsafe_allow_html=True)

    elif (confirmed_buy or confirmed_sell) and session_ok:
        is_long_lock = confirmed_buy
        lock_col = T['secondary'] if is_long_lock else T['danger']
        lock_rgb = T['secondary_rgb'] if is_long_lock else T['danger_rgb']
        lock_hdr = f"🟢 CONFIRMED LOCK // {'LIMIT' if use_limit_entry else 'MARKET'} BUY (LONG)" if is_long_lock else f"🔴 CONFIRMED LOCK // {'LIMIT' if use_limit_entry else 'MARKET'} SELL (SHORT)"
        st.markdown(f"""
<div class="directive-box" style="background: linear-gradient(135deg, rgba({lock_rgb}, 0.15), rgba(5, 12, 24, 0.94)); border: 1px solid {lock_col}; border-left: 5px solid {lock_col}; box-shadow: 0 0 28px rgba({lock_rgb}, 0.16);">
<div style="font-family: 'Orbitron', sans-serif; font-size: 0.96rem; font-weight: 900; color: {lock_col}; letter-spacing: 0.1em;">
{lock_hdr}
</div>
<div class="directive-grid">
<div class="directive-cell"><div class="directive-label">Entry ({'20 EMA' if use_limit_entry else 'Close'})</div><div class="directive-val">{pine_entry:.{p_dec}f}</div></div>
<div class="directive-cell"><div class="directive-label">Stop Loss (-1R)</div><div class="directive-val" style="color:{T['danger']};">{pine_sl:.{p_dec}f}</div></div>
<div class="directive-cell"><div class="directive-label">TP1 (+{tp1_r_level}R)</div><div class="directive-val" style="color:{T['primary']};">{pine_tp1:.{p_dec}f}</div></div>
<div class="directive-cell"><div class="directive-label">TP2 (+{tp_mult:.1f}R)</div><div class="directive-val" style="color:{T['secondary']};">{pine_tp2:.{p_dec}f}</div></div>
<div class="directive-cell"><div class="directive-label">TP3 (+{tp3_r_level}R)</div><div class="directive-val" style="color:{T['warn']};">{pine_tp3:.{p_dec}f}</div></div>
<div class="directive-cell"><div class="directive-label">Risk Size</div><div class="directive-val" style="color:#f8fafc;">{sizing_label}</div></div>
</div>
<div style="font-family: 'JetBrains Mono', monospace; font-size: 0.73rem; color: #cbd5e1; margin-top: 9px;">
EXECUTION ZONE: <b>{entry_band_lo:.{p_dec}f} – {entry_band_hi:.{p_dec}f}</b> &nbsp;|&nbsp; ADX {closed_row['ADX']:.1f} &nbsp;|&nbsp; {mgmt_note}
</div>
<div class="inval-strip">⚠️ {inval_text}</div>
</div>
""", unsafe_allow_html=True)
        st.code(
            f"{'BUY' if is_long_lock else 'SELL'} {selected_label} ({'LIMIT' if use_limit_entry else 'MARKET'}) | "
            f"ENTRY: {pine_entry:.{p_dec}f} ({entry_band_lo:.{p_dec}f}-{entry_band_hi:.{p_dec}f}) | "
            f"SL: {pine_sl:.{p_dec}f} | TP1: {pine_tp1:.{p_dec}f} | TP2: {pine_tp2:.{p_dec}f} | TP3: {pine_tp3:.{p_dec}f} | SIZE: {sizing_label}",
            language="text"
        )

    elif (forming_buy or forming_sell) and session_ok and not sel_benched:
        form_side = "BUY (LONG)" if forming_buy else "SELL (SHORT)"
        st.markdown(f"""
<div class="directive-box" style="background: rgba(32, 24, 6, 0.86); border: 1px solid {T['warn']}; border-left: 5px solid {T['warn']};">
<div style="font-family:'Orbitron',sans-serif; font-size:0.93rem; font-weight:900; color:{T['warn']}; letter-spacing:0.1em;">
🟡 SETUP FORMING // {form_side} — AWAIT CANDLE CLOSE
</div>
<div style="font-family:'JetBrains Mono',monospace; font-size:0.76rem; color:#e2e8f0; margin-top:8px; line-height:1.6;">
ZONE: {entry_band_lo:.{p_dec}f}–{entry_band_hi:.{p_dec}f} | SL: {pine_sl:.{p_dec}f}<br>
TP1 ({tp1_r_level}R): {pine_tp1:.{p_dec}f} | TP2 ({tp_mult:.1f}R): {pine_tp2:.{p_dec}f} | TP3 ({tp3_r_level}R): {pine_tp3:.{p_dec}f}
</div>
<div class="inval-strip">⚠️ {inval_text}</div>
</div>
""", unsafe_allow_html=True)

    else:
        blocker_pills_html = "".join(f'<span class="blocker-pill">✕ {html.escape(b)}</span>' for b in blockers_9[:5])
        st.markdown(f"""
<div class="directive-box" style="background: {T['panel']}; border: 1px solid rgba({T['primary_rgb']}, 0.28); border-left: 4px solid {T['primary']};">
<div style="font-family: 'Orbitron', sans-serif; font-size: 0.90rem; font-weight: 700; color: {T['primary']}; letter-spacing: 0.1em;">
🛰️ NO TRADE // {passed_9}/9 CONFIRMED — WATCHING {closed_row['Tempo_20EMA']:.{p_dec}f} (20 EMA)
</div>
<div style="margin-top:8px;">
<span style="font-family:'Orbitron',sans-serif; font-size:0.62rem; color:#94a3b8; letter-spacing:0.1em;">ACTIVE BLOCKERS:</span><br>
{blocker_pills_html if blocker_pills_html else '<span class="blocker-pill">Awaiting closed bar trigger</span>'}
</div>
<div class="inval-strip">⚠️ {inval_text}</div>
</div>
""", unsafe_allow_html=True)

    act_c1, act_c2 = st.columns([1.05, 1.45])
    with act_c1:
        if st.button(f"📝 LOG {pine_dir_txt} PLAY CARD", use_container_width=True, key=f"log_j_{pair}"):
            st.session_state.signal_journal.append({
                "ID": f"WR-{len(st.session_state.signal_journal)+1:03d}",
                "Logged (EST)": now_est.strftime("%Y-%m-%d %H:%M"),
                "Pitch": selected_label,
                "TF": timeframe.upper(),
                "Order": "LIMIT" if use_limit_entry else "MARKET",
                "Side": pine_dir_txt,
                "Status": "OPEN",
                "Entry": round(pine_entry, p_dec),
                "SL": round(pine_sl, p_dec),
                "TP1": round(pine_tp1, p_dec),
                "TP2": round(pine_tp2, p_dec),
                "TP3": round(pine_tp3, p_dec),
                "Size": sizing_label,
                "Confluence": f"{passed_9}/9 ({avg_confluence:.0f}%)",
                "Net R": 0.0
            })
            st.toast(f"Logged immutable play card for {selected_label} {pine_dir_txt}.")
    with act_c2:
        st.caption(f"Immutable Audit Journal: {len(st.session_state.signal_journal)} card(s) tracked.")

    with st.expander(f"📋 TRADINGVIEW PINE v6 LEVEL SYNC ({pine_dir_txt} 3-TIER BRACKET)", expanded=False):
        pine_v6_code = f"""//@version=6
indicator("War Room v6.3 // {selected_label}", overlay=true)
hline({pine_entry:.{p_dec}f}, "Entry ({pine_dir_txt})", color=color.new(color.aqua, 15), linestyle=hline.style_solid, linewidth=2)
hline({pine_sl:.{p_dec}f}, "Stop Loss (-1.0R)", color=color.new(color.red, 10), linestyle=hline.style_dashed, linewidth=2)
hline({pine_tp1:.{p_dec}f}, "TP1 (+{tp1_r_level}R)", color=color.new(color.teal, 20), linestyle=hline.style_dotted, linewidth=1)
hline({pine_tp2:.{p_dec}f}, "TP2 (+{tp_mult:.1f}R)", color=color.new(color.lime, 10), linestyle=hline.style_dashed, linewidth=2)
hline({pine_tp3:.{p_dec}f}, "TP3 (+{tp3_r_level}R)", color=color.new(color.yellow, 20), linestyle=hline.style_dotted, linewidth=1)
hline({inval_px:.{p_dec}f}, "Invalidation", color=color.new(color.orange, 30), linestyle=hline.style_dotted)"""
        st.code(pine_v6_code, language="pinescript")

with col_spider:
    if sel_news_blocked:
        sp_col, sp_fill = T['danger'], f"rgba({T['danger_rgb']}, 0.22)"
    elif avg_confluence >= 78.0:
        sp_col, sp_fill = T['secondary'], f"rgba({T['secondary_rgb']}, 0.24)"
    else:
        sp_col, sp_fill = T['primary'], f"rgba({T['primary_rgb']}, 0.20)"

    spider_fig = go.Figure()
    spider_fig.add_trace(go.Scatterpolar(
        r=radar_vals + [radar_vals[0]],
        theta=radar_cats + [radar_cats[0]],
        fill='toself', fillcolor=sp_fill,
        line=dict(color=sp_col, width=2.2), marker=dict(size=4, color=sp_col), name="Confluence"
    ))
    spider_fig.update_layout(
        template="plotly_dark", paper_bgcolor="rgba(0,0,0,0)",
        title=dict(text=f"CONFLUENCE RADAR // {avg_confluence:.0f}%", font=dict(family="Orbitron, sans-serif", size=10, color=sp_col), x=0.5),
        polar=dict(
            bgcolor="rgba(6, 12, 26, 0.72)",
            radialaxis=dict(visible=True, range=[0, 100], showticklabels=False, gridcolor=f"rgba({T['primary_rgb']}, 0.14)"),
            angularaxis=dict(tickfont=dict(family="JetBrains Mono, monospace", size=9, color="#cbd5e1"), gridcolor=f"rgba({T['primary_rgb']}, 0.14)")
        ),
        showlegend=False, margin=dict(l=28, r=28, t=38, b=16), height=235
    )
    st.plotly_chart(spider_fig, use_container_width=True, key=f"spider_{pair}_{theme_name}")

with col_defcon:
    adx_val = float(closed_row['ADX'])
    atr_ratio = float(closed_row['ATR_14'] / max(closed_row['ATR_BASE'], 1e-9)) if pd.notna(closed_row['ATR_BASE']) else 1.0
    if adx_val >= 38:
        defcon_lbl, defcon_col = "DEFCON 1 // BREAKOUT", T['secondary']
    elif adx_val >= 28:
        defcon_lbl, defcon_col = "DEFCON 2 // HIGH VELOCITY", T['primary']
    elif adx_val >= adx_min:
        defcon_lbl, defcon_col = "DEFCON 3 // TREND ACTIVE", T['warn']
    elif adx_val >= 16:
        defcon_lbl, defcon_col = "DEFCON 4 // BUILDING", "#94a3b8"
    else:
        defcon_lbl, defcon_col = "DEFCON 5 // DEAD CHOP", T['danger']

    gauge_fig = go.Figure(go.Indicator(
        mode="gauge+number", value=round(adx_val, 1),
        number={'font': {'family': 'JetBrains Mono, monospace', 'size': 26, 'color': '#f8fafc'}},
        title={'text': f"{defcon_lbl}<br><span style='font-size:10px;color:#94a3b8;'>ATR EXPANSION: {atr_ratio:.2f}x</span>",
               'font': {'family': 'Orbitron, sans-serif', 'size': 10, 'color': defcon_col}},
        gauge={
            'axis': {'range': [0, 50], 'tickcolor': '#475569', 'tickfont': {'size': 9, 'color': '#64748b'}},
            'bar': {'color': defcon_col, 'thickness': 0.30},
            'bgcolor': 'rgba(6, 12, 26, 0.7)', 'borderwidth': 1,
            'bordercolor': f'rgba({T["primary_rgb"]}, 0.25)',
            'steps': [
                {'range': [0, adx_min], 'color': f'rgba({T["danger_rgb"]}, 0.14)'},
                {'range': [adx_min, 32], 'color': f'rgba({T["primary_rgb"]}, 0.14)'},
                {'range': [32, 50], 'color': f'rgba({T["secondary_rgb"]}, 0.18)'}
            ],
            'threshold': {'line': {'color': '#ffffff', 'width': 2}, 'thickness': 0.8, 'value': adx_min}
        }
    ))
    gauge_fig.update_layout(paper_bgcolor="rgba(0,0,0,0)", margin=dict(l=16, r=16, t=42, b=10), height=235)
    st.plotly_chart(gauge_fig, use_container_width=True, key=f"defcon_{pair}_{theme_name}")

# --- 3-Timeframe Confirmation Scorecard (5m | 15m | 1h) ---
with st.expander(f"📋 3-TIMEFRAME CONFIRMATION MATRIX // {selected_label.upper()} (5M · 15M · 1H)", expanded=False):
    sc_cols = st.columns(3)
    scorecard_specs = [("5m", "15m"), ("15m", "1h"), ("1h", "1d")]
    for idx_sc, (ltf_k, htf_k) in enumerate(scorecard_specs):
        with sc_cols[idx_sc]:
            df_l = flow_frames_cache.get(ltf_k)
            df_h = flow_frames_cache.get(htf_k)
            if df_l is None:
                df_l = download_ltf_ticker(pair, ltf_k, MTF_CONFIG[ltf_k]["ltf_period"])
            if df_h is None:
                df_h = download_htf_ticker(pair, htf_k, MTF_CONFIG[htf_k]["htf_period"])
            proc_sc = process_mtf_indicators(df_l, df_h, use_htf, adx_min, pullback_atr_depth, enforce_ext_gate, max_extension_atr)
            if proc_sc is not None and len(proc_sc) >= 5:
                r_sc = proc_sc.iloc[-2]
                s_ok_sc, _ = evaluate_session_timing(selected_label, now_est, ltf_k)
                b_bull_sc, cnt_sc, chk_sc, _ = evaluate_pitch_diagnostics(
                    r_sc, bool(r_sc.get('HTF_Bull', True)), bool(r_sc.get('HTF_Bear', True)),
                    adx_min, max_extension_atr, enforce_ext_gate, s_ok_sc, sel_news_blocked, enforce_news_shield, p_dec
                )
                b_col_sc = T['secondary'] if b_bull_sc else T['danger']
                rows_html = "".join(
                    f'<div class="check-row"><span style="color:{"#a7f3d0" if ok else "#94a3b8"};">'
                    f'{"✓" if ok else "✕"} {html.escape(lbl)}</span>'
                    f'<span style="color:{T["secondary"] if ok else "#64748b"};">{html.escape(det)}</span></div>'
                    for ok, lbl, det in chk_sc
                )
                st.markdown(f"""
<div class="score-col-card">
<div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:8px;">
<span style="font-family:'Orbitron',sans-serif; font-size:0.86rem; font-weight:700; color:#f8fafc;">{ltf_k.upper()}</span>
<span style="font-family:'JetBrains Mono',monospace; font-size:0.74rem; font-weight:700; color:{b_col_sc};">
{'BULL' if b_bull_sc else 'BEAR'} · {cnt_sc}/9
</span>
</div>
{rows_html}
</div>
""", unsafe_allow_html=True)
            else:
                st.caption(f"{ltf_k.upper()}: Insufficient bars.")

# --- AI Assistant Manager Tactical Debrief (Gemini 3.5 Flash-Lite + Voice Synthesis) ---
def format_debrief_for_speech(raw_text: str) -> str:
    clean = re.sub(r"[*#`>_•]", " ", raw_text)
    replacements = {
        "EUR/JPY": "Euro Yen", "USD/JPY": "Dollar Yen", "GBP/JPY": "Pound Yen",
        "EUR/USD": "Euro Dollar", "GBP/USD": "Pound Dollar", "USD/CAD": "Dollar Loonie",
        "AUD/USD": "Aussie Dollar", "BTC/USD": "Bitcoin", "GC=F": "Gold",
        "PDH": "previous day high", "PDL": "previous day low",
        "ADX": "A D X", "RSI": "R S I", "EMA": "E M A", "MFE": "average peak R",
        "+DI": "plus D I", "-DI": "minus D I", "R:R": "risk to reward", "PF": "profit factor",
    }
    for k, v in replacements.items():
        clean = clean.replace(k, v)
    return re.sub(r"\s+", " ", clean).strip()

ai_col1, ai_col2 = st.columns([1.45, 3.55])
with ai_col1:
    run_ai_debrief = st.button(f"🧠 VOICE DEBRIEF ({selected_label.split()[0]})", use_container_width=True)
with ai_col2:
    st.caption(
        f"Generates & speaks a 3-bullet read of structure, MFE Peak R, blockers & invalidation "
        f"({'🇯🇲 Jamaican Patois' if is_patois else '🇺🇸 Institutional Quant'})."
    )

debrief_text_key = f"ai_debrief_{pair}"
debrief_audio_key = f"ai_debrief_audio_{pair}"
debrief_autoplay_key = f"ai_debrief_autoplay_{pair}"

if run_ai_debrief:
    if not GENAI_AVAILABLE:
        st.warning("`google-genai` package is not installed. Ensure `google-genai` is in `requirements.txt`.")
    elif not gemini_api_key:
        st.warning("Add `GEMINI_API_KEY` to Streamlit Cloud Secrets to activate the AI Assistant Manager.")
    else:
        with st.spinner("Running tactical pitch analysis & synthesizing voice..."):
            try:
                client = genai.Client(api_key=gemini_api_key)
                style_instruction = (
                    "Speak in sharp, authentic Jamaican Patois mixed with elite football/soccer tactical analogies and quant trading discipline. Write naturally so it sounds great spoken aloud."
                    if is_patois else
                    "Speak like a ruthless institutional prop-desk risk manager using sharp football/soccer tactical metaphors. Write naturally so it sounds great spoken aloud."
                )
                debrief_prompt = (
                    f"{style_instruction}\n"
                    f"Give Commander {operator_name} a tight 3-bullet pre-trade tactical debrief (max 105 words total) for {selected_label} on {timeframe} ({order_badge}, anchored to {htf_tf}):\n"
                    f"- Price: {price_fmt} | 20 EMA: {closed_row['Tempo_20EMA']:.{p_dec}f} ({ext_now:+.2f} ATR) | 200 EMA: {closed_row['Midfield_200EMA']:.{p_dec}f}\n"
                    f"- Support/Resistance: {swing_support:.{p_dec}f} to {swing_resist:.{p_dec}f} (at {price_loc_pct:.0f}% of range) | {inval_text}\n"
                    f"- Confirmations: {passed_9}/9 | Active Blockers: {', '.join(blockers_9) if blockers_9 else 'None — Setup Armed'}\n"
                    f"- Macro {htf_tf} 50 EMA: {htf_badge_txt} | ADX: {closed_row['ADX']:.1f} (+DI {closed_row['Plus_DI']:.1f} / -DI {closed_row['Minus_DI']:.1f}) | RSI: {closed_row['RSI']:.1f}\n"
                    f"- Backtest ({order_badge}): {sel_stats['net_r']:+.2f} R across {sel_stats['plays']} plays | True WR {sel_stats['wr']:.1f}% | Avg Peak R (MFE) +{sel_stats['avg_mfe']:.2f} R vs TP2 {target_rr:.1f} R | PF {sel_stats['pf']:.2f} | Benched: {sel_benched}\n"
                    f"Output exactly 3 concise bullets: (1) Pitch Structure & Extension, (2) Blockers & MFE Target Fit, (3) Manager's Verdict (Strike / Wait / Bench)."
                )
                ai_resp = client.models.generate_content(model="gemini-3.5-flash-lite", contents=debrief_prompt)
                debrief_txt = ai_resp.text.strip()
                spoken_txt = format_debrief_for_speech(debrief_txt)
                debrief_b64 = (
                    synthesize_elevenlabs_b64(spoken_txt, el_api_key, active_voice_id)
                    if (el_api_key and active_voice_id) else ""
                )
                st.session_state[debrief_text_key] = debrief_txt
                st.session_state[debrief_audio_key] = debrief_b64
                st.session_state[debrief_autoplay_key] = True
            except Exception as e:
                st.error(f"AI Manager Debrief error: {e}")

if debrief_text_key in st.session_state:
    debrief_body = st.session_state[debrief_text_key]
    debrief_b64 = st.session_state.get(debrief_audio_key, "")
    debrief_spoken_json = json.dumps(format_debrief_for_speech(debrief_body))
    should_play_debrief = bool(st.session_state.get(debrief_autoplay_key, False))
    if should_play_debrief:
        st.session_state[debrief_autoplay_key] = False

    st.markdown(f"""
<div class="ai-debrief-box">
<div style="font-family:'Orbitron',sans-serif; font-size:0.74rem; font-weight:700; color:{T['primary']}; letter-spacing:0.12em; margin-bottom:6px;">
🧠 ASSISTANT MANAGER TACTICAL DEBRIEF // {selected_label.upper()}
</div>
{html.escape(debrief_body).replace(chr(10), '<br>')}
</div>
""", unsafe_allow_html=True)

    voice_src_tag = "STUDIO VOICE" if debrief_b64 else "BROWSER VOICE"
    components.html(f"""
    <style>
        body {{ margin: 4px 0 0 0; padding: 0; background: transparent; display: flex; gap: 8px; align-items: center; }}
        .db-btn {{
            padding: 7px 14px;
            background: linear-gradient(135deg, rgba({T['primary_rgb']}, 0.20), rgba({T['secondary_rgb']}, 0.14));
            border: 1px solid {T['primary']}; border-radius: 6px; color: #f8fafc;
            font-family: 'Orbitron', monospace, sans-serif; font-size: 11px; font-weight: 700;
            letter-spacing: 1px; cursor: pointer; text-transform: uppercase;
        }}
        .db-btn:hover {{ border-color: {T['secondary']}; box-shadow: 0 0 14px rgba({T['secondary_rgb']}, 0.4); }}
        .db-stop {{
            padding: 7px 12px; background: rgba({T['danger_rgb']}, 0.16);
            border: 1px solid {T['danger']}; border-radius: 6px; color: {T['danger']};
            font-family: 'Orbitron', monospace, sans-serif; font-size: 11px; font-weight: 700; cursor: pointer;
        }}
    </style>
    <button class="db-btn" onclick="playDebrief()">🔊 PLAY DEBRIEF ({voice_src_tag})</button>
    <button class="db-stop" onclick="stopDebrief()">⏹ STOP</button>
    <script>
        const dText = {debrief_spoken_json};
        const dB64 = "{debrief_b64}";
        const dPatois = {"true" if is_patois else "false"};
        const dAuto = {"true" if should_play_debrief else "false"};
        let dAudio = null;

        function stopDebrief() {{
            if (dAudio) {{ dAudio.pause(); dAudio.currentTime = 0; }}
            if ('speechSynthesis' in window) window.speechSynthesis.cancel();
        }}
        function playDebrief() {{
            stopDebrief();
            if (dB64) {{
                dAudio = new Audio("data:audio/mpeg;base64," + dB64);
                dAudio.play().catch(() => {{}});
                return;
            }}
            if (!('speechSynthesis' in window)) return;
            const u = new SpeechSynthesisUtterance(dText);
            const vs = window.speechSynthesis.getVoices();
            let pref = null;
            if (dPatois) {{
                pref = vs.find(v => /en[-_]JM/i.test(v.lang))
                    || vs.find(v => /en[-_]GB/i.test(v.lang) && /Male|Daniel|Ryan|George/i.test(v.name))
                    || vs.find(v => /en[-_]GB/i.test(v.lang))
                    || vs.find(v => v.lang && v.lang.startsWith('en'));
                u.rate = 0.94; u.pitch = 0.85;
            }} else {{
                pref = vs.find(v => /Google US English|Microsoft Guy|Microsoft Aria|Samantha|Alex/i.test(v.name))
                    || vs.find(v => /en[-_]US/i.test(v.lang))
                    || vs.find(v => v.lang && v.lang.startsWith('en'));
                u.rate = 1.02; u.pitch = 0.92;
            }}
            if (pref) u.voice = pref;
            window.speechSynthesis.speak(u);
        }}
        if (dAuto) {{
            if (dB64 || window.speechSynthesis.getVoices().length > 0) {{ playDebrief(); }}
            else {{ window.speechSynthesis.onvoiceschanged = () => playDebrief(); }}
        }}
    </script>
    """, height=42)

# =========================================================
# 13. TradingView-Clarity Chart + R:R Box + FVG & Liquidity Sweep Overlays
# =========================================================
st.write("")
zc1, zc2, zc3, zc4, zc5, zc6 = st.columns([1.85, 0.90, 0.90, 0.95, 0.95, 0.75])
with zc1:
    zoom_choice = st.radio(
        "🔍 Chart Zoom",
        ["80 Bars", "120 Bars", "240 Bars", "Full"],
        index=1, horizontal=True, key=f"zoom_{pair}"
    )
with zc2:
    show_rr_box = st.checkbox("📦 R:R Box", value=True, key=f"rrbox_{pair}")
with zc3:
    show_fvg = st.checkbox("🟪 FVG Zones", value=True, key=f"fvg_{pair}")
with zc4:
    show_sweeps = st.checkbox("💧 Sweeps", value=True, key=f"sweeps_{pair}")
with zc5:
    clean_arrows = st.checkbox("🎯 De-Clutter", value=True, key=f"declutter_{pair}")
with zc6:
    show_rsi_overlay = st.checkbox("📉 RSI", value=False, key=f"show_rsi_{pair}")

zoom_map = {"80 Bars": 80, "120 Bars": 120, "240 Bars": 240, "Full": len(df)}
chart_df = df.tail(min(len(df), zoom_map[zoom_choice])).copy()

ema20_col = "#00f0ff" if T['ema20'].lower() == T['candle_up'].lower() else T['ema20']
ema200_col = "#f8fafc" if T['ema200'].lower() == T['candle_up'].lower() else T['ema200']

vis_high = float(chart_df['High'].max())
vis_low = float(chart_df['Low'].min())
if show_rr_box:
    vis_high = max(vis_high, pine_tp2, pine_sl)
    vis_low = min(vis_low, pine_tp2, pine_sl)

vis_span = max(vis_high - vis_low, float(chart_df['ATR_14'].iloc[-1]) * 4.0)
y_pad = vis_span * 0.08
y_min_plot = vis_low - y_pad
y_max_plot = vis_high + y_pad

def filter_signal_clusters(df_slice, col_name, min_gap=4):
    idxs = np.where(df_slice[col_name].values)[0]
    kept = []
    last_i = -999
    for idx in idxs:
        if idx - last_i >= min_gap:
            kept.append(idx)
            last_i = idx
    return df_slice.iloc[kept]

if clean_arrows:
    gap_n = max(int(loss_cooldown_bars), 3)
    buy_plays = filter_signal_clusters(chart_df, 'Striker_Buy', min_gap=gap_n)
    sell_plays = filter_signal_clusters(chart_df, 'Striker_Sell', min_gap=gap_n)
else:
    buy_plays = chart_df[chart_df['Striker_Buy']]
    sell_plays = chart_df[chart_df['Striker_Sell']]

arrow_offset = float(chart_df['ATR_14'].median()) * 0.55

fig = make_subplots(rows=2, cols=1, shared_xaxes=True, vertical_spacing=0.04, row_heights=[0.78, 0.22])

if show_fvg or show_sweeps:
    fvg_list, bull_sw_df, bear_sw_df = detect_fvg_and_sweeps(chart_df)
    if show_fvg:
        for fvg in fvg_list:
            f_fill = "rgba(192, 132, 252, 0.14)" if fvg["type"] == "BULL" else "rgba(251, 146, 60, 0.14)"
            f_line = "rgba(192, 132, 252, 0.45)" if fvg["type"] == "BULL" else "rgba(251, 146, 60, 0.45)"
            fig.add_shape(
                type="rect", x0=fvg["x0"], x1=fvg["x1"], y0=fvg["y0"], y1=fvg["y1"],
                fillcolor=f_fill, line=dict(color=f_line, width=1, dash="dot"),
                layer="below", row=1, col=1
            )
    if show_sweeps:
        if not bull_sw_df.empty:
            fig.add_trace(go.Scatter(
                x=bull_sw_df.index, y=bull_sw_df['Low'] - (arrow_offset * 0.45),
                mode='markers', marker=dict(symbol='diamond', size=7, color='#38bdf8', line=dict(color='#030712', width=1)),
                name="Bull Sweep"
            ), row=1, col=1)
        if not bear_sw_df.empty:
            fig.add_trace(go.Scatter(
                x=bear_sw_df.index, y=bear_sw_df['High'] + (arrow_offset * 0.45),
                mode='markers', marker=dict(symbol='diamond', size=7, color='#fb923c', line=dict(color='#030712', width=1)),
                name="Bear Sweep"
            ), row=1, col=1)

fig.add_trace(go.Candlestick(
    x=chart_df.index,
    open=chart_df['Open'], high=chart_df['High'], low=chart_df['Low'], close=chart_df['Close'],
    increasing=dict(line=dict(color=T['candle_up'], width=1.2), fillcolor=T['candle_up']),
    decreasing=dict(line=dict(color=T['candle_down'], width=1.2), fillcolor=T['candle_down']),
    whiskerwidth=0.35, name="Price"
), row=1, col=1)

fig.add_trace(go.Scatter(
    x=chart_df.index, y=chart_df['Tempo_20EMA'],
    line=dict(color=ema20_col, width=1.8), name="Tempo 20 EMA"
), row=1, col=1)

fig.add_trace(go.Scatter(
    x=chart_df.index, y=chart_df['Midfield_200EMA'],
    line=dict(color=ema200_col, width=2.2), name="Midfield 200 EMA"
), row=1, col=1)

if 'HTF_50EMA' in chart_df.columns and not chart_df['HTF_50EMA'].isna().all():
    fig.add_trace(go.Scatter(
        x=chart_df.index, y=chart_df['HTF_50EMA'],
        line=dict(color=T['htf_ema'], width=2.0, dash='dash'), name=f"Macro {htf_tf.upper()} 50 EMA"
    ), row=1, col=1)

if show_rr_box and len(chart_df) >= 3:
    diffs = chart_df.index.to_series().diff().dropna()
    bar_delta = diffs.median() if not diffs.empty else pd.Timedelta(minutes=15)
    box_start = chart_df.index[-2] if (confirmed_buy or confirmed_sell) else chart_df.index[-1]
    box_end = project_trading_timestamp(box_start, 14, bar_delta, is_crypto)
    pad_end = project_trading_timestamp(box_end, 5, bar_delta, is_crypto)

    fig.add_trace(go.Scatter(
        x=[pad_end], y=[pine_entry], mode='markers',
        marker=dict(opacity=0, size=1), showlegend=False, hoverinfo='skip'
    ), row=1, col=1)

    fig.add_shape(
        type="rect", x0=box_start, x1=box_end,
        y0=min(pine_entry, pine_tp2), y1=max(pine_entry, pine_tp2),
        fillcolor=f"rgba({T['secondary_rgb']}, 0.15)",
        line=dict(color=T['secondary'], width=1.2, dash="dot"), row=1, col=1
    )
    fig.add_shape(
        type="line", x0=box_start, x1=box_end, y0=pine_tp1, y1=pine_tp1,
        line=dict(color=T['primary'], width=1.0, dash="dot"), row=1, col=1
    )
    fig.add_shape(
        type="rect", x0=box_start, x1=box_end,
        y0=min(pine_entry, pine_sl), y1=max(pine_entry, pine_sl),
        fillcolor=f"rgba({T['danger_rgb']}, 0.18)",
        line=dict(color=T['danger'], width=1.2, dash="dot"), row=1, col=1
    )
    fig.add_annotation(
        x=box_end, y=pine_tp1, text=f" TP1 +{tp1_r_level}R ({pine_tp1:.{p_dec}f})",
        showarrow=False, xanchor="left",
        font=dict(size=9, color=T['primary'], family="JetBrains Mono, monospace"), row=1, col=1
    )
    fig.add_annotation(
        x=box_end, y=pine_tp2, text=f" TP2 +{tp_mult:.1f}R ({pine_tp2:.{p_dec}f})",
        showarrow=False, xanchor="left",
        font=dict(size=9, color=T['secondary'], family="JetBrains Mono, monospace"), row=1, col=1
    )
    fig.add_annotation(
        x=box_end, y=pine_sl, text=f" SL -1.0R ({pine_sl:.{p_dec}f})",
        showarrow=False, xanchor="left",
        font=dict(size=9, color=T['danger'], family="JetBrains Mono, monospace"), row=1, col=1
    )

live_px = float(chart_df['Close'].iloc[-1])
fig.add_hline(
    y=live_px, line_dash="dot", line_color=f"rgba({T['primary_rgb']}, 0.65)", line_width=1.2,
    annotation_text=f" LIVE {live_px:.{p_dec}f} ", annotation_position="top right",
    annotation_bgcolor=T['primary'],
    annotation_font=dict(size=10, color="#030712", family="JetBrains Mono, monospace"), row=1, col=1
)

if show_goal_lines:
    if y_min_plot - vis_span * 0.25 <= pdh_val <= y_max_plot + vis_span * 0.25:
        y_max_plot = max(y_max_plot, pdh_val + y_pad * 0.5)
        fig.add_hline(
            y=pdh_val, line_dash="dot", line_color="rgba(0, 255, 157, 0.55)", line_width=1.2,
            annotation_text=f"PDH {pdh_val:.{p_dec}f}", annotation_position="top left",
            annotation_font=dict(size=10, color=T['secondary']), row=1, col=1
        )
    if y_min_plot - vis_span * 0.25 <= pdl_val <= y_max_plot + vis_span * 0.25:
        y_min_plot = min(y_min_plot, pdl_val - y_pad * 0.5)
        fig.add_hline(
            y=pdl_val, line_dash="dot", line_color="rgba(255, 42, 95, 0.55)", line_width=1.2,
            annotation_text=f"PDL {pdl_val:.{p_dec}f}", annotation_position="bottom left",
            annotation_font=dict(size=10, color=T['danger']), row=1, col=1
        )

fig.add_trace(go.Scatter(
    x=buy_plays.index, y=buy_plays['Low'] - arrow_offset, mode='markers',
    marker=dict(symbol='triangle-up', size=13, color=T['secondary'], line=dict(color='#030712', width=1.4)),
    name="MTF Buy"
), row=1, col=1)

fig.add_trace(go.Scatter(
    x=sell_plays.index, y=sell_plays['High'] + arrow_offset, mode='markers',
    marker=dict(symbol='triangle-down', size=13, color=T['danger'], line=dict(color='#030712', width=1.4)),
    name="MTF Sell"
), row=1, col=1)

fig.add_hrect(y0=0, y1=adx_min, fillcolor=f"rgba({T['danger_rgb']}, 0.08)", line_width=0, row=2, col=1)
fig.add_trace(go.Scatter(
    x=chart_df.index, y=chart_df['ADX'], line=dict(color=T['primary'], width=2.0),
    fill='tozeroy', fillcolor=f"rgba({T['primary_rgb']}, 0.10)", name="ADX Velocity"
), row=2, col=1)

if show_rsi_overlay:
    fig.add_trace(go.Scatter(
        x=chart_df.index, y=chart_df['RSI'],
        line=dict(color=T['htf_ema'], width=1.3, dash='dot'), name="RSI Stamina"
    ), row=2, col=1)

fig.add_hline(
    y=adx_min, line_dash="dash", line_color=f"rgba({T['primary_rgb']}, 0.70)", line_width=1.2,
    annotation_text=f"ADX GATE {adx_min}", annotation_position="top left",
    annotation_font=dict(size=9, color=T['primary']), row=2, col=1
)

fig.add_annotation(
    text=f"{selected_label.split()[0]} · {timeframe.upper()}",
    xref="paper", yref="paper", x=0.5, y=0.62, showarrow=False,
    font=dict(family="Orbitron, sans-serif", size=38, color="rgba(255, 255, 255, 0.045)")
)

fig.update_layout(
    template="plotly_dark",
    paper_bgcolor="rgba(3, 7, 18, 0.0)", plot_bgcolor="rgba(6, 12, 26, 0.90)",
    xaxis_rangeslider_visible=False, hovermode="x unified", height=640,
    margin=dict(l=10, r=18, t=30, b=10), uirevision=f"{pair}_{zoom_choice}_{show_rr_box}_{show_fvg}_{show_sweeps}",
    font=dict(family="JetBrains Mono, monospace", size=11, color="#94a3b8"),
    legend=dict(orientation="h", yanchor="bottom", y=1.01, xanchor="left", x=0, bgcolor="rgba(0,0,0,0)", font=dict(size=10, color="#e2e8f0"))
)

fig.update_yaxes(
    side="right", range=[y_min_plot, y_max_plot], tickformat=f".{p_dec}f",
    showgrid=True, gridwidth=1, gridcolor=f"rgba({T['primary_rgb']}, 0.07)",
    showspikes=True, spikemode="across", spikecolor=f"rgba({T['primary_rgb']}, 0.35)", spikethickness=1, row=1, col=1
)
fig.update_yaxes(
    side="right", range=[0, 100 if show_rsi_overlay else max(55, float(chart_df['ADX'].max()) + 8)],
    showgrid=True, gridwidth=1, gridcolor=f"rgba({T['primary_rgb']}, 0.06)", row=2, col=1
)
fig.update_xaxes(
    showgrid=True, gridwidth=1, gridcolor=f"rgba({T['primary_rgb']}, 0.06)",
    showspikes=True, spikemode="across", spikecolor=f"rgba({T['primary_rgb']}, 0.35)", spikethickness=1
)
if not is_crypto:
    fig.update_xaxes(rangebreaks=[dict(bounds=["sat", "mon"])])

st.plotly_chart(fig, use_container_width=True, key=f"pitch_{pair}_{theme_name}_{zoom_choice}_{show_rr_box}_{show_fvg}_{show_sweeps}")

# =========================================================
# 14. Expectancy Audit (MFE + Limit Fill), Guru Audit, Session Breakdown & Journal
# =========================================================
st.write("---")
st.markdown(f"### 📊 MATCH EXPECTANCY AUDIT: `{selected_label}` [{timeframe.upper()} · {order_badge}]")

perf_df, perf_meta = calculate_historical_performance(
    df, selected_label, timeframe, is_usd_unit, pip_scale, p_dec, metric_label,
    target_rr, trade_management, stop_model, loss_cooldown_bars, spread_r_penalty,
    tp1_r_level, use_limit_entry, limit_expiry_bars
)

if not perf_df.empty:
    completed = perf_df[perf_df['Result'].isin(['WIN', 'LOSS', 'SCRATCH'])].copy()
    wins = len(completed[completed['Result'] == 'WIN'])
    scratches = len(completed[completed['Result'] == 'SCRATCH'])
    losses = len(completed[completed['Result'] == 'LOSS'])
    total_decided = wins + losses

    win_rate = (wins / total_decided * 100) if total_decided > 0 else 0.0
    net_r = float(completed['r_numeric'].sum())
    avg_mfe_sel = float(completed['mfe_numeric'].mean())
    med_mfe_sel = float(completed['mfe_numeric'].median())
    gross_win = float(completed.loc[completed['r_numeric'] > 0, 'r_numeric'].sum())
    gross_loss = abs(float(completed.loc[completed['r_numeric'] < 0, 'r_numeric'].sum()))
    profit_factor = (gross_win / gross_loss) if gross_loss > 0 else (9.99 if gross_win > 0 else 0.0)
    guru_tp1_wr, guru_trash_wr, tp1_hits, trashed_n = compute_guru_metrics(completed, guru_trash_pct / 100.0)

    equity_series = pd.concat([pd.Series([0.0]), completed['r_numeric'].cumsum().reset_index(drop=True)], ignore_index=True)
    max_dd = float((equity_series - equity_series.cummax()).min())

    b1, b2, b3, b4, b5 = st.columns(5)
    fill_note = f"Fill {perf_meta['fill_rate']:.0f}% ({perf_meta['missed_limits']} missed)" if use_limit_entry else f"Spread -{spread_r_penalty:.2f}R/trade"
    b1.metric("Disciplined Plays", f"{len(perf_df)} Filled", fill_note)
    b2.metric("True Quant WR", f"{win_rate:.1f}%", f"{wins}W - {scratches}BE - {losses}L")
    b3.metric("Avg Peak R (MFE)", f"+{avg_mfe_sel:.2f} R", f"Median +{med_mfe_sel:.2f} R")
    b4.metric("Net Expectancy", f"{net_r:+.2f} R", delta=f"PF {profit_factor:.2f}" if net_r > 0 else f"-PF {profit_factor:.2f}")
    b5.metric("Max Drawdown", f"{max_dd:.2f} R", f"TP2 1:{target_rr:.1f} | {'NO BE' if 'No Breakeven' in trade_management else '+1R BE'}")

    if show_guru_audit:
        wr_inflation = guru_trash_wr - win_rate
        st.markdown(f"""
<div class="guru-banner">
<div style="font-family:'Orbitron',sans-serif; font-size:0.78rem; font-weight:900; color:{T['warn']}; letter-spacing:0.12em;">
🤡 GURU MARKETING WIN RATE vs. 📊 TRUE QUANT EXPECTANCY (AUDIT ONLY)
</div>
<div style="display:grid; grid-template-columns:repeat(auto-fit, minmax(175px, 1fr)); gap:12px; margin-top:8px; font-family:'JetBrains Mono',monospace; font-size:0.78rem;">
<div><span style="color:#94a3b8;">TRUE FULL-TP2 WR:</span><br><b style="font-size:1.08rem; color:{T['secondary'] if net_r >= 0 else T['danger']};">{win_rate:.1f}%</b> ({net_r:+.2f} R net)</div>
<div><span style="color:#94a3b8;">GURU TP1 (+{tp1_r_level}R) WR:</span><br><b style="font-size:1.08rem; color:{T['warn']};">{guru_tp1_wr:.1f}%</b> ({tp1_hits}/{len(completed)} hit TP1)</div>
<div><span style="color:#94a3b8;">GURU TRASH-{guru_trash_pct}%L WR:</span><br><b style="font-size:1.08rem; color:{T['danger']};">{guru_trash_wr:.1f}%</b> ({trashed_n}L hidden · +{wr_inflation:.1f}% lift)</div>
<div><span style="color:#94a3b8;">ENGINE AUTHORITY:</span><br><b style="font-size:0.86rem; color:{T['primary']};">LOCKED TO TRUE NET R</b></div>
</div>
</div>
""", unsafe_allow_html=True)

    eq_col, mc_col = st.columns([1.0, 1.15])

    with eq_col:
        eq_color = T['secondary'] if net_r >= 0 else T['danger']
        eq_fill = f"rgba({T['secondary_rgb']}, 0.14)" if net_r >= 0 else f"rgba({T['danger_rgb']}, 0.14)"
        eq_fig = go.Figure()
        eq_fig.add_trace(go.Scatter(
            x=list(range(len(equity_series))), y=equity_series, mode='lines+markers',
            line=dict(color=eq_color, width=2.4), marker=dict(size=5, color=eq_color),
            fill='tozeroy', fillcolor=eq_fill, name="Cumulative R"
        ))
        eq_fig.add_hline(y=0, line_dash="dash", line_color="rgba(148, 163, 184, 0.45)")
        eq_fig.update_layout(
            template="plotly_dark", paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(6, 12, 26, 0.72)",
            height=265, margin=dict(l=12, r=12, t=30, b=12),
            title=dict(text=f"HISTORICAL R-EQUITY CURVE ({order_badge})", font=dict(family="Orbitron, sans-serif", size=10, color=T['primary'])),
            xaxis_title="Closed Plays", yaxis_title="Net R",
            font=dict(family="JetBrains Mono, monospace", size=10, color="#94a3b8")
        )
        eq_fig.update_xaxes(showgrid=True, gridcolor=f"rgba({T['primary_rgb']}, 0.05)")
        eq_fig.update_yaxes(showgrid=True, gridcolor=f"rgba({T['primary_rgb']}, 0.05)")
        st.plotly_chart(eq_fig, use_container_width=True, key=f"eq_{pair}_{theme_name}_{use_limit_entry}")

    with mc_col:
        mc_horizon = st.radio("Monte Carlo Horizon", [50, 100], horizontal=True, index=0, key=f"mc_h_{pair}")
        n_sims = 500
        rng = np.random.default_rng(42)
        p_win = float(np.clip(win_rate / 100.0, 0.01, 0.99)) if total_decided > 0 else 0.45
        eff_win_r = max(float(target_rr) - spread_r_penalty, 0.1)
        eff_loss_r = 1.0 + spread_r_penalty
        draws = rng.random((n_sims, mc_horizon)) < p_win
        step_mult = np.where(draws, 1.0 + (risk_pct * eff_win_r), 1.0 - (risk_pct * eff_loss_r))
        paths = np.empty((n_sims, mc_horizon + 1))
        paths[:, 0] = account_nav
        paths[:, 1:] = account_nav * np.cumprod(step_mult, axis=1)

        p10, p50, p90 = np.percentile(paths, [10, 50, 90], axis=0)
        x_mc = list(range(mc_horizon + 1))

        mc_fig = go.Figure()
        mc_fig.add_trace(go.Scatter(x=x_mc, y=p90, mode='lines', line=dict(color=T['secondary'], width=1.4, dash='dot'), name=f"90th Pct (${p90[-1]:,.0f})"))
        mc_fig.add_trace(go.Scatter(
            x=x_mc, y=p10, mode='lines', line=dict(color=T['danger'], width=1.4, dash='dot'),
            fill='tonexty', fillcolor=f"rgba({T['primary_rgb']}, 0.10)", name=f"10th Pct (${p10[-1]:,.0f})"
        ))
        mc_fig.add_trace(go.Scatter(x=x_mc, y=p50, mode='lines', line=dict(color=T['primary'], width=2.6), name=f"Median (${p50[-1]:,.0f})"))
        mc_fig.add_hline(y=account_nav, line_dash="dash", line_color="rgba(148, 163, 184, 0.4)")
        mc_fig.update_layout(
            template="plotly_dark", paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(6, 12, 26, 0.72)",
            height=228, margin=dict(l=12, r=12, t=30, b=10),
            title=dict(text=f"MONTE CARLO CONE ({n_sims} SIMS // TRUE WR {win_rate:.0f}%)", font=dict(family="Orbitron, sans-serif", size=10, color=T['primary'])),
            xaxis_title="Future Trades", yaxis_title="Account NAV ($)",
            font=dict(family="JetBrains Mono, monospace", size=10, color="#94a3b8"),
            legend=dict(orientation="h", yanchor="bottom", y=1.01, xanchor="right", x=1, bgcolor="rgba(0,0,0,0)", font=dict(size=9))
        )
        mc_fig.update_xaxes(showgrid=True, gridcolor=f"rgba({T['primary_rgb']}, 0.05)")
        mc_fig.update_yaxes(showgrid=True, gridcolor=f"rgba({T['primary_rgb']}, 0.05)")
        st.plotly_chart(mc_fig, use_container_width=True, key=f"mc_{pair}_{mc_horizon}_{theme_name}_{use_limit_entry}")

    sess_rows = []
    for s_name, grp in completed.groupby("Session"):
        sw = len(grp[grp['Result'] == 'WIN'])
        sb = len(grp[grp['Result'] == 'SCRATCH'])
        sl = len(grp[grp['Result'] == 'LOSS'])
        sdec = sw + sl
        swr = (sw / sdec * 100.0) if sdec > 0 else 0.0
        snet = float(grp['r_numeric'].sum())
        smfe = float(grp['mfe_numeric'].mean())
        sgw = float(grp.loc[grp['r_numeric'] > 0, 'r_numeric'].sum())
        sgl = abs(float(grp.loc[grp['r_numeric'] < 0, 'r_numeric'].sum()))
        spf = (sgw / sgl) if sgl > 0 else (9.99 if sgw > 0 else 0.0)
        sess_rows.append({
            "Session Window": s_name, "Plays": len(grp),
            "Record (W-BE-L)": f"{sw}W - {sb}BE - {sl}L",
            "Win Rate": f"{swr:.1f}%", "Avg Peak R": f"+{smfe:.2f} R",
            "Profit Factor": f"{spf:.2f}", "Net R": round(snet, 2)
        })

    sb_col1, sb_col2 = st.columns([1.20, 1.0])
    with sb_col1:
        with st.expander(f"🌍 SESSION EDGE BREAKDOWN // {selected_label.upper()}", expanded=True):
            if sess_rows:
                sess_df = pd.DataFrame(sess_rows).sort_values(by="Net R", ascending=False)
                sess_df["Net R"] = sess_df["Net R"].apply(lambda x: f"{x:+.2f} R")
                st.dataframe(sess_df, use_container_width=True, hide_index=True)

    with sb_col2:
        with st.expander(f"🗂️ DETAILED MATCH CALL LOG ({len(perf_df)} PLAYS)", expanded=False):
            st.dataframe(
                perf_df.drop(columns=['r_numeric', 'mfe_numeric', 'is_recent_half', 'tp1_touched']).iloc[::-1],
                use_container_width=True, hide_index=True
            )
else:
    st.info(f"No filled plays recorded during active liquidity windows under {order_badge} mode.")

# --- Immutable Forward Play Cards Journal ---
with st.expander(f"📓 IMMUTABLE FORWARD PLAY JOURNAL ({len(st.session_state.signal_journal)} LOGGED)", expanded=bool(st.session_state.signal_journal)):
    if st.session_state.signal_journal:
        j_df = pd.DataFrame(st.session_state.signal_journal)
        closed_j = j_df[j_df['Status'].isin(['WIN', 'LOSS'])]
        j_net_r = float(closed_j['Net R'].sum()) if not closed_j.empty else 0.0
        st.caption(f"FORWARD LEDGER (NO DELETE-LOSER TRASH ICON): {len(closed_j)} CLOSED | FORWARD NET R: {j_net_r:+.2f} R")
        st.dataframe(j_df.iloc[::-1], use_container_width=True, hide_index=True)

        open_ids = [r["ID"] for r in st.session_state.signal_journal if r["Status"] == "OPEN"]
        if open_ids:
            gc1, gc2, gc3, gc4 = st.columns([1.2, 1.0, 1.0, 1.2])
            pick_id = gc1.selectbox("Grade Open Play Card", open_ids, key="grade_pick_id")
            if gc2.button("✅ MARK WIN (+TP2)", use_container_width=True):
                for item in st.session_state.signal_journal:
                    if item["ID"] == pick_id:
                        item["Status"] = "WIN"
                        item["Net R"] = round(float(target_rr) - spread_r_penalty, 2)
                st.rerun()
            if gc3.button("❌ MARK LOSS (-1R)", use_container_width=True):
                for item in st.session_state.signal_journal:
                    if item["ID"] == pick_id:
                        item["Status"] = "LOSS"
                        item["Net R"] = round(-1.0 - spread_r_penalty, 2)
                st.rerun()
            with gc4:
                st.download_button(
                    "⬇️ EXPORT CSV",
                    data=j_df.to_csv(index=False).encode("utf-8"),
                    file_name=f"war_room_journal_{now_est.strftime('%Y%m%d')}.csv",
                    mime="text/csv", use_container_width=True
                )
        else:
            st.download_button(
                "⬇️ EXPORT IMMUTABLE JOURNAL CSV",
                data=j_df.to_csv(index=False).encode("utf-8"),
                file_name=f"war_room_journal_{now_est.strftime('%Y%m%d')}.csv",
                mime="text/csv"
            )
    else:
        st.caption("Click **📝 LOG PLAY CARD** inside the Active Directive Panel to track forward calls in Net R.")

# =========================================================
# 15. Thread-Safe 24/7 Telegram Sentinel Daemon (v6.3 Synced)
# =========================================================
@st.cache_resource
def get_sentinel_state():
    return {
        "benched": set(),
        "auto_bench": True,
        "news_shield": True,
        "rr_target": 1.5,
        "tp1_r": 0.35,
        "use_limit": False,
        "use_ext_gate": True,
        "max_ext_atr": 1.5,
        "started": False
    }

sentinel_state = get_sentinel_state()
sentinel_state["benched"] = set(benched_pitches)
sentinel_state["auto_bench"] = bool(auto_bench_losers)
sentinel_state["news_shield"] = bool(enforce_news_shield)
sentinel_state["rr_target"] = float(target_rr)
sentinel_state["tp1_r"] = float(tp1_r_level)
sentinel_state["use_limit"] = bool(use_limit_entry)
sentinel_state["use_ext_gate"] = bool(enforce_ext_gate)
sentinel_state["max_ext_atr"] = float(max_extension_atr)

def run_sentinel_background(bot_token, chat_id, shared_state):
    alerted_cache = {}
    cfg_15m = MTF_CONFIG["15m"]
    cached_news = []
    last_news_fetch = 0.0

    while True:
        try:
            now_mono = time.time()
            if now_mono - last_news_fetch >= 1800:
                cached_news, _ = fetch_red_folder_news_raw()
                last_news_fetch = now_mono

            rr_live = float(shared_state.get("rr_target", 1.5))
            tp1_live = float(shared_state.get("tp1_r", 0.35))
            use_lim = bool(shared_state.get("use_limit", False))
            use_bench = bool(shared_state.get("auto_bench", True))
            use_news_shield = bool(shared_state.get("news_shield", True))
            use_ext = bool(shared_state.get("use_ext_gate", True))
            max_ext = float(shared_state.get("max_ext_atr", 1.5))
            benched_now = set(shared_state.get("benched", set()))
            ref_utc = datetime.now(pytz.UTC)

            for lbl, sym in WATCHLIST.items():
                if use_bench and lbl in benched_now:
                    continue

                if use_news_shield:
                    blocked, _, _ = evaluate_news_shield(sym, cached_news, ref_utc)
                    if blocked:
                        continue

                df_ltf = fetch_ticker_raw(sym, "15m", cfg_15m["ltf_period"])
                df_htf = fetch_ticker_raw(sym, cfg_15m["htf"], cfg_15m["htf_period"])
                df_t = process_mtf_indicators(df_ltf, df_htf, True, 20, 0.45, use_ext, max_ext)

                if df_t is None or len(df_t) < 7:
                    continue

                closed_idx = len(df_t) - 2
                closed_bar = df_t.iloc[closed_idx]
                stamp = str(closed_bar.name)

                if alerted_cache.get(lbl) == stamp:
                    continue

                sess_ok, sess_name = evaluate_session_timing(lbl, datetime.now(est_tz), "15m")
                is_buy = bool(closed_bar['Striker_Buy'])
                is_sell = bool(closed_bar['Striker_Sell'])

                if (is_buy or is_sell) and sess_ok:
                    _, _, _, is_usd, p_dec_t, scale_t, m_lbl = get_asset_specs(sym)
                    entry_p = float(closed_bar['Tempo_20EMA']) if use_lim else float(closed_bar['Close'])
                    stop_d = compute_stop_distance(df_t, closed_idx, is_buy, is_usd, scale_t, "Volatility (1.5x ATR)", entry_override=entry_p)
                    band_h = float(closed_bar['ATR_14']) * 0.12
                    dist_u = stop_d / scale_t
                    ord_tag = "LIMIT (20 EMA)" if use_lim else "MARKET (CLOSE)"

                    if is_buy:
                        sl_p = entry_p - stop_d
                        tp1_p = entry_p + (stop_d * tp1_live)
                        tp2_p = entry_p + (stop_d * rr_live)
                        tp3_p = entry_p + (stop_d * (rr_live + 1.0))
                        hdr = f"🟢 <b>TARGET LOCK // {ord_tag} BUY</b>"
                    else:
                        sl_p = entry_p + stop_d
                        tp1_p = entry_p - (stop_d * tp1_live)
                        tp2_p = entry_p - (stop_d * rr_live)
                        tp3_p = entry_p - (stop_d * (rr_live + 1.0))
                        hdr = f"🔴 <b>TARGET LOCK // {ord_tag} SELL</b>"

                    msg = (
                        f"{hdr}\n\n"
                        f"🏟️ <b>Pitch:</b> <code>{lbl}</code> [15m + 1H]\n"
                        f"⏱️ <b>Session:</b> {sess_name}\n"
                        f"🎯 <b>Entry:</b> <code>{entry_p:.{p_dec_t}f}</code> (Zone {entry_p-band_h:.{p_dec_t}f}–{entry_p+band_h:.{p_dec_t}f})\n"
                        f"🛑 <b>Stop Loss:</b> <code>{sl_p:.{p_dec_t}f}</code> (-{dist_u:.1f} {m_lbl})\n"
                        f"🥉 <b>TP1 (+{tp1_live}R):</b> <code>{tp1_p:.{p_dec_t}f}</code>\n"
                        f"🥇 <b>TP2 (+{rr_live:.1f}R):</b> <code>{tp2_p:.{p_dec_t}f}</code>\n"
                        f"🏆 <b>TP3 (+{rr_live+1.0:.1f}R):</b> <code>{tp3_p:.{p_dec_t}f}</code>\n"
                        f"⚡ <b>ADX:</b> {closed_bar['ADX']:.1f} (+DI {closed_bar['Plus_DI']:.0f}/-DI {closed_bar['Minus_DI']:.0f}) | <b>Ext:</b> {closed_bar['Ext_ATR']:+.2f} ATR\n"
                        f"🛡️ <b>Shields:</b> News Clear | Quant Auto-Bench Verified"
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

if tg_token and tg_chat_id and not sentinel_state["started"]:
    sentinel_state["started"] = True
    t = threading.Thread(target=run_sentinel_background, args=(tg_token, tg_chat_id, sentinel_state), daemon=True)
    t.start()