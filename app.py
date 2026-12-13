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
import uuid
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
    page_title="WAR ROOM // QUANT MISSION CONTROL v6.2",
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

TF_TRIO_MAP = {
    "5m":  ["5m", "15m", "1h"],
    "15m": ["5m", "15m", "1h"],
    "30m": ["15m", "30m", "4h"],
    "1h":  ["15m", "1h", "4h"],
    "4h":  ["1h", "4h", "1d"],
    "1d":  ["1h", "4h", "1d"]
}

def get_secret_safe(key_name, fallback=""):
    try:
        val = st.secrets.get(key_name)
        if val:
            return str(val).strip()
    except Exception:
        pass
    return os.getenv(key_name, fallback).strip()

# =========================================================
# 3. Session State: Operator Clearance, Voice Cache & Play Cards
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
# 4. Sidebar Command Deck, Execution Mode & Win-Rate Engine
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

entry_exec_mode = st.sidebar.radio(
    "Entry Order Type",
    ["Market (Candle Close)", "Limit (20 EMA Pullback)"],
    index=0,
    help="Limit mode anchors Entry/SL/TP directly on the 20 EMA instead of chasing the closed bounce."
)

use_htf = st.sidebar.checkbox(f"Lock {htf_tf.upper()} Macro Anchor (50 EMA)", value=True)
auto_bench_losers = st.sidebar.checkbox(
    "🛡️ Auto-Bench Negative-R Pitches",
    value=True,
    help="Automatically benches any pitch with Real Net R <= 0 or PF < 1.0 on the Radar & Telegram Sentinel."
)
enforce_news_shield = st.sidebar.checkbox("🚨 Red-Folder News Shield (±45m)", value=True)
show_goal_lines = st.sidebar.checkbox("🥅 Plot PDH / PDL Goal Lines", value=True)

target_rr = st.sidebar.select_slider("Target R:R Profile (TP2)", options=[1.0, 1.2, 1.5, 2.0, 2.5, 3.0], value=1.5)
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
loss_cooldown_bars = st.sidebar.slider(
    "Post-Loss Cooldown (Bars)",
    min_value=0, max_value=8, value=4, step=1
)
spread_r_penalty = st.sidebar.slider(
    "Spread / Slippage Penalty (R)",
    min_value=0.0, max_value=0.25, value=0.08, step=0.02
)

st.sidebar.write("---")
st.sidebar.markdown("### 🎭 WIN-RATE ENGINE")
wr_display_mode = st.sidebar.selectbox(
    "Scoreboard Mode",
    ["🎭 Manipulated (Marketing)", "⚖️ Side-by-Side Audit", "📐 Real Quant Only"],
    index=0
)
manip_count_tp1 = st.sidebar.checkbox(
    "Count TP1 Touch as Full Win",
    value=True,
    help="Reclassifies any trade that hits TP1 before SL as WIN · TP1 even if it later stops out."
)
manip_tp1_r = st.sidebar.slider("TP1 Early-Win Level (R)", min_value=0.25, max_value=1.0, value=0.50, step=0.05)
manip_prune_pct = st.sidebar.slider(
    "Prune / Trash Losses (%)",
    min_value=0, max_value=90, value=50, step=10,
    help="Drops this share of remaining losses from the Marketing Win Rate denominator (like deleting bad cards)."
)

st.sidebar.write("---")
st.sidebar.markdown("### 🛡️ RISK TELEMETRY")
account_nav = st.sidebar.number_input("Account NAV ($)", value=500.0, step=50.0)
risk_pct = st.sidebar.slider("Cash Risk per Trade (%)", min_value=0.5, max_value=3.0, value=1.5, step=0.5) / 100.0
max_margin_pct = st.sidebar.slider("Max Margin Cap (%)", min_value=10, max_value=50, value=30, step=5) / 100.0
risk_dollars_preview = account_nav * risk_pct
reward_dollars_preview = risk_dollars_preview * float(target_rr)
st.sidebar.caption(
    f"RISK: ${risk_dollars_preview:,.2f} | REWARD: +${reward_dollars_preview:,.2f} | "
    f"DAILY MAX CAP (2L): -${risk_dollars_preview * 2:,.2f}"
)

st.sidebar.write("---")
st.sidebar.markdown("### 📡 SENTINEL LINK")
tg_token = get_secret_safe("TELEGRAM_BOT_TOKEN")
tg_chat_id = get_secret_safe("TELEGRAM_CHAT_ID")
gemini_api_key = get_secret_safe("GEMINI_API_KEY")
sentinel_status = "🟢 ARMED (24/7)" if (tg_token and tg_chat_id) else "⚪ STANDBY (Add TG Secrets)"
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
                        f"⚡ <b>WAR ROOM v6.2 LINK VERIFIED</b>\n"
                        f"Operator: <code>{safe_op_html}</code>\n"
                        f"Engine: {entry_exec_mode} | 1.5x ATR | 1:{target_rr:.1f} R:R | News Shield: {'ON' if enforce_news_shield else 'OFF'}"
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
    font-size: 0.70rem !important;
    font-weight: 700 !important;
    letter-spacing: 0.14em;
    text-transform: uppercase;
    color: {T['label']} !important;
}}
div[data-testid="stMetricValue"] div {{
    font-family: 'JetBrains Mono', monospace !important;
    font-size: 1.50rem !important;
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
    letter-spacing: 0.07em;
    font-size: 0.73rem !important;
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
    font-family: 'JetBrains Mono', monospace; font-size: 0.74rem; font-weight: 700;
    padding: 5px 13px; border-radius: 20px; letter-spacing: 0.08em; text-transform: uppercase;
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
.squad-grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(140px, 1fr)); gap: 10px; margin: 10px 0 14px 0; }}
.squad-tile {{
    background: rgba(4, 10, 22, 0.82); border: 1px solid rgba({T['primary_rgb']}, 0.20);
    border-radius: 6px; padding: 8px 12px;
}}
.squad-lbl {{ font-family: 'Orbitron', sans-serif; font-size: 0.62rem; color: #94a3b8; letter-spacing: 0.11em; text-transform: uppercase; }}
.squad-val {{ font-family: 'JetBrains Mono', monospace; font-size: 0.86rem; font-weight: 700; margin-top: 3px; }}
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
.directive-box {{ border-radius: 4px 14px 4px 14px; padding: 16px 20px; margin: 10px 0 12px 0; backdrop-filter: blur(14px); }}
.directive-grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(118px, 1fr)); gap: 9px; margin-top: 10px; }}
.directive-cell {{ background: rgba(3, 7, 18, 0.68); border: 1px solid rgba(255, 255, 255, 0.08); border-radius: 6px; padding: 8px 10px; }}
.directive-label {{ font-family: 'Orbitron', sans-serif; font-size: 0.60rem; color: #94a3b8; letter-spacing: 0.11em; text-transform: uppercase; }}
.directive-val {{ font-family: 'JetBrains Mono', monospace; font-size: 1.00rem; font-weight: 700; color: #f8fafc; margin-top: 3px; }}
.blocker-pill {{
    display: inline-block; font-family: 'JetBrains Mono', monospace; font-size: 0.72rem;
    background: rgba({T['danger_rgb']}, 0.14); border: 1px solid rgba({T['danger_rgb']}, 0.45);
    color: #fecdd3; border-radius: 5px; padding: 3px 8px; margin: 4px 5px 0 0;
}}
.tf-matrix-grid {{ display: grid; grid-template-columns: repeat(3, 1fr); gap: 10px; margin: 10px 0 14px 0; }}
.tf-card {{
    background: rgba(4, 10, 22, 0.88); border: 1px solid rgba({T['primary_rgb']}, 0.24);
    border-radius: 8px; padding: 12px 14px;
}}
.tf-card-hdr {{
    display: flex; justify-content: space-between; align-items: center;
    border-bottom: 1px solid rgba(255,255,255,0.08); padding-bottom: 6px; margin-bottom: 8px;
}}
.tf-row {{
    font-family: 'JetBrains Mono', monospace; font-size: 0.72rem; line-height: 1.62;
    display: flex; align-items: center; gap: 6px;
}}
.play-card {{
    background: rgba(6, 11, 22, 0.92); border: 1px solid rgba({T['primary_rgb']}, 0.24);
    border-radius: 10px; padding: 12px 14px; margin-bottom: 6px;
}}
.play-badge {{
    display: inline-block; font-family: 'JetBrains Mono', monospace; font-size: 0.68rem;
    font-weight: 700; padding: 2px 8px; border-radius: 4px; margin-left: 6px;
}}
.manip-banner {{
    background: linear-gradient(90deg, rgba({T['secondary_rgb']}, 0.14), rgba(6, 12, 26, 0.94));
    border: 1px solid {T['secondary']}; border-radius: 8px; padding: 10px 16px;
    display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 10px;
    margin-bottom: 10px;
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
# 7. Red-Folder Economic News Shield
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
# 9. Split Caching, Indicators, FVG/Sweep & Backtest + Manip Engine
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

def process_mtf_indicators(df_ltf, df_htf, enforce_htf, adx_threshold, pb_atr_depth):
    if df_ltf is None or len(df_ltf) < 55:
        return None

    df_ltf = df_ltf.copy()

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

    hl = df['High'] - df['Low']
    hc = (df['High'] - df['Close'].shift(1)).abs()
    lc = (df['Low'] - df['Close'].shift(1)).abs()
    tr = pd.concat([hl, hc, lc], axis=1).max(axis=1)
    df['ATR_14'] = tr.ewm(alpha=1/14, adjust=False).mean()
    df['ATR_BASE'] = df['ATR_14'].rolling(50, min_periods=14).mean()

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

    delta = df['Close'].diff()
    gain = delta.where(delta > 0, 0.0).ewm(alpha=1/14, adjust=False).mean()
    loss = (-delta.where(delta < 0, 0.0)).ewm(alpha=1/14, adjust=False).mean()
    rs = gain / loss.replace(0, np.nan)
    df['RSI'] = (100 - (100 / (1 + rs))).fillna(50)

    slope_diff = df['Midfield_200EMA'] - df['Midfield_200EMA'].shift(5)
    df['EMA200_Slope_Bull'] = slope_diff > (df['ATR_14'] * 0.015)
    df['EMA200_Slope_Bear'] = slope_diff < -(df['ATR_14'] * 0.015)

    box_buffer = df['ATR_14'] * pb_atr_depth
    bull_pullback = (df['Low'] <= df['Tempo_20EMA'] + (box_buffer * 0.5)) & (df['Close'] >= df['Tempo_20EMA'] - box_buffer)
    bear_rally = (df['High'] >= df['Tempo_20EMA'] - (box_buffer * 0.5)) & (df['Close'] <= df['Tempo_20EMA'] + box_buffer)

    body_size = (df['Close'] - df['Open']).abs()
    lower_wick = df[['Open', 'Close']].min(axis=1) - df['Low']
    upper_wick = df['High'] - df[['Open', 'Close']].max(axis=1)

    bull_rejection = (lower_wick >= body_size * 0.45) | ((df['Close'] > df['Open']) & (df['Close'] <= df['Tempo_20EMA'] + box_buffer))
    bear_rejection = (upper_wick >= body_size * 0.45) | ((df['Close'] < df['Open']) & (df['Close'] >= df['Tempo_20EMA'] - box_buffer))

    df['Bull_Pullback'] = bull_pullback
    df['Bear_Rally'] = bear_rally
    df['Bull_Rejection'] = bull_rejection
    df['Bear_Rejection'] = bear_rejection

    has_velocity = df['ADX'] >= adx_threshold
    bull_structure = (df['Close'] > df['Midfield_200EMA']) & df['EMA200_Slope_Bull'] & has_velocity & (df['Plus_DI'] > df['Minus_DI'])
    bear_structure = (df['Close'] < df['Midfield_200EMA']) & df['EMA200_Slope_Bear'] & has_velocity & (df['Minus_DI'] > df['Plus_DI'])

    htf_long_ok = df['HTF_Bull'] if enforce_htf else True
    htf_short_ok = df['HTF_Bear'] if enforce_htf else True

    df['Striker_Buy'] = bull_structure & bull_pullback & bull_rejection & (df['RSI'] >= 40) & (df['RSI'] <= 62) & htf_long_ok
    df['Striker_Sell'] = bear_structure & bear_rally & bear_rejection & (df['RSI'] >= 38) & (df['RSI'] <= 60) & htf_short_ok

    return df

def detect_fvgs(df_slice, max_per_side=3):
    """Detects recent 3-candle Fair Value Gaps (imbalances) and tracks mitigation."""
    if df_slice is None or len(df_slice) < 5:
        return []
    bull_fvgs, bear_fvgs = [], []
    highs = df_slice['High'].values
    lows = df_slice['Low'].values
    atrs = df_slice['ATR_14'].values
    idxs = df_slice.index

    for i in range(2, len(df_slice)):
        min_gap = float(atrs[i]) * 0.25 if np.isfinite(atrs[i]) else 0.0
        # Bullish FVG: candle[i].Low > candle[i-2].High
        if lows[i] > highs[i - 2] + min_gap:
            gap_bot, gap_top = float(highs[i - 2]), float(lows[i])
            mitigated_idx = idxs[-1]
            for j in range(i + 1, len(df_slice)):
                if lows[j] <= gap_bot:
                    mitigated_idx = idxs[j]
                    break
            bull_fvgs.append({"type": "BULL", "x0": idxs[i - 1], "x1": mitigated_idx, "y0": gap_bot, "y1": gap_top})

        # Bearish FVG: candle[i].High < candle[i-2].Low
        if highs[i] < lows[i - 2] - min_gap:
            gap_bot, gap_top = float(highs[i]), float(lows[i - 2])
            mitigated_idx = idxs[-1]
            for j in range(i + 1, len(df_slice)):
                if highs[j] >= gap_top:
                    mitigated_idx = idxs[j]
                    break
            bear_fvgs.append({"type": "BEAR", "x0": idxs[i - 1], "x1": mitigated_idx, "y0": gap_bot, "y1": gap_top})

    return bull_fvgs[-max_per_side:] + bear_fvgs[-max_per_side:]

def detect_liquidity_sweeps(df_slice, lookback=12):
    """Detects SSL/BSL wick sweeps past prior rolling swing highs/lows that snap back inside."""
    if df_slice is None or len(df_slice) < lookback + 3:
        return pd.DataFrame(), pd.DataFrame()
    tmp = df_slice.copy()
    prev_high = tmp['High'].shift(1).rolling(lookback, min_periods=lookback).max()
    prev_low = tmp['Low'].shift(1).rolling(lookback, min_periods=lookback).min()

    bull_sweep = (tmp['Low'] < prev_low) & (tmp['Close'] > prev_low) & (tmp['Close'] > tmp['Open'])
    bear_sweep = (tmp['High'] > prev_high) & (tmp['Close'] < prev_high) & (tmp['Close'] < tmp['Open'])
    return tmp[bull_sweep], tmp[bear_sweep]

def evaluate_tf_checklist(df_tf, session_ok, news_blocked, adx_threshold, enforce_htf):
    """Evaluates 9 deterministic rules on the last closed bar of a given timeframe."""
    if df_tf is None or len(df_tf) < 5:
        return "N/A", 0, []
    r = df_tf.iloc[-2]
    is_bull = bool(r['Close'] > r['Midfield_200EMA'])
    regime = "BULL" if is_bull else "BEAR"
    if float(r['ADX']) < adx_threshold:
        regime = "RANGE"

    if is_bull:
        checks = [
            ("HTF 50 EMA Macro", bool(r.get('HTF_Bull', True)) if enforce_htf else True),
            ("200 EMA Slope", bool(r['EMA200_Slope_Bull'])),
            ("EMA Fan (20 > 200)", bool(r['Tempo_20EMA'] > r['Midfield_200EMA'])),
            (f"ADX Vel (≥ {adx_threshold})", bool(r['ADX'] >= adx_threshold)),
            ("+DI Dominance", bool(r['Plus_DI'] > r['Minus_DI'])),
            ("20 EMA Strike Zone", bool(r['Bull_Pullback'])),
            ("Rejection Wick/Close", bool(r['Bull_Rejection'])),
            ("RSI Band (40–62)", bool(40 <= r['RSI'] <= 62)),
            ("Session & News Clear", bool(session_ok and not news_blocked))
        ]
    else:
        checks = [
            ("HTF 50 EMA Macro", bool(r.get('HTF_Bear', True)) if enforce_htf else True),
            ("200 EMA Slope", bool(r['EMA200_Slope_Bear'])),
            ("EMA Fan (20 < 200)", bool(r['Tempo_20EMA'] < r['Midfield_200EMA'])),
            (f"ADX Vel (≥ {adx_threshold})", bool(r['ADX'] >= adx_threshold)),
            ("-DI Dominance", bool(r['Minus_DI'] > r['Plus_DI'])),
            ("20 EMA Strike Zone", bool(r['Bear_Rally'])),
            ("Rejection Wick/Close", bool(r['Bear_Rejection'])),
            ("RSI Band (38–60)", bool(38 <= r['RSI'] <= 60)),
            ("Session & News Clear", bool(session_ok and not news_blocked))
        ]
    score = sum(1 for _, ok in checks if ok)
    return regime, score, checks

def diagnose_trade_blockers(row, session_ok, news_blocked, sel_benched, enforce_htf, adx_threshold, pb_atr_depth, htf_label):
    """Returns exact human-readable blockers explaining why NO TRADE fired on the closed bar."""
    blockers = []
    is_bull = bool(row['Close'] > row['Midfield_200EMA'])
    atr_val = max(float(row['ATR_14']), 1e-9)
    dist_ema_atr = (float(row['Close']) - float(row['Tempo_20EMA'])) / atr_val

    if news_blocked:
        blockers.append("Red-Folder News Lock (±45m)")
    if sel_benched:
        blockers.append("Pitch Auto-Benched (Negative Net R)")
    if not session_ok:
        blockers.append("Off-Hours Liquidity Window")

    if float(row['ADX']) < adx_threshold:
        blockers.append(f"ADX {row['ADX']:.1f} < {adx_threshold} gate")

    if is_bull:
        if enforce_htf and not bool(row.get('HTF_Bull', True)):
            blockers.append(f"{htf_label.upper()} 50 EMA Bearish")
        if not bool(row['EMA200_Slope_Bull']):
            blockers.append("200 EMA Slope Flat/Down")
        if not (float(row['Plus_DI']) > float(row['Minus_DI'])):
            blockers.append(f"DI Opposed (+DI {row['Plus_DI']:.0f} vs -DI {row['Minus_DI']:.0f})")
        if not bool(row['Bull_Pullback']):
            blockers.append(f"Outside 20 EMA Zone ({dist_ema_atr:+.2f} ATR)")
        elif not bool(row['Bull_Rejection']):
            blockers.append("No Bullish Rejection Wick")
        if not (40 <= float(row['RSI']) <= 62):
            blockers.append(f"RSI {row['RSI']:.1f} outside [40–62]")
    else:
        if enforce_htf and not bool(row.get('HTF_Bear', True)):
            blockers.append(f"{htf_label.upper()} 50 EMA Bullish")
        if not bool(row['EMA200_Slope_Bear']):
            blockers.append("200 EMA Slope Flat/Up")
        if not (float(row['Minus_DI']) > float(row['Plus_DI'])):
            blockers.append(f"DI Opposed (-DI {row['Minus_DI']:.0f} vs +DI {row['Plus_DI']:.0f})")
        if not bool(row['Bear_Rally']):
            blockers.append(f"Outside 20 EMA Zone ({dist_ema_atr:+.2f} ATR)")
        elif not bool(row['Bear_Rejection']):
            blockers.append("No Bearish Rejection Wick")
        if not (38 <= float(row['RSI']) <= 60):
            blockers.append(f"RSI {row['RSI']:.1f} outside [38–60]")

    return ("LONG" if is_bull else "SHORT"), blockers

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
    tp1_r=0.50, use_limit_mode=False
):
    trades = []
    in_trade = False
    active = {}
    pending_limit = None
    use_be = ("Move to BE" in management_mode)
    cooldown_until = -1
    mid_idx = 50 + max((len(df) - 50) // 2, 1)

    for i in range(50, len(df) - 1):
        row = df.iloc[i]

        # Check pending Limit (20 EMA) order fill
        if pending_limit is not None and not in_trade:
            if i > pending_limit['expires']:
                pending_limit = None
            elif row['Low'] <= pending_limit['entry'] <= row['High']:
                in_trade = True
                active = pending_limit
                pending_limit = None

        if in_trade:
            if active['type'] == 'BUY':
                if row['High'] >= active['tp1']:
                    active['tp1_hit'] = True
                if use_be and not active['be_triggered'] and row['High'] >= active['be_threshold']:
                    active['sl'] = active['entry']
                    active['be_triggered'] = True

                if row['Low'] <= active['sl']:
                    res = "SCRATCH" if active['be_triggered'] else "LOSS"
                    r_val = round((-spread_penalty) if active['be_triggered'] else (-1.0 - spread_penalty), 2)
                    pips_real = 0.0 if active['be_triggered'] else -active['risk']
                    trades.append({
                        "Match Time": active['time'], "Tactic": "BUY", "Session": active['session'],
                        "Entry": active['entry'], "Stop Loss": active['sl'], "Target": active['tp'],
                        f"Risk ({metric_label})": active['risk'], "Result": res,
                        "TP1 Hit": active['tp1_hit'],
                        "R-Return": f"{r_val:+.2f} R", "r_numeric": r_val,
                        "pips_real": pips_real, "pips_tp1": active['pips_tp1'],
                        "is_recent_half": active['is_recent_half']
                    })
                    if res == "LOSS":
                        cooldown_until = i + cooldown_bars
                    in_trade = False
                elif row['High'] >= active['tp']:
                    r_val = round(rr_target - spread_penalty, 2)
                    trades.append({
                        "Match Time": active['time'], "Tactic": "BUY", "Session": active['session'],
                        "Entry": active['entry'], "Stop Loss": active['sl'], "Target": active['tp'],
                        f"Risk ({metric_label})": active['risk'], "Result": "WIN",
                        "TP1 Hit": True,
                        "R-Return": f"{r_val:+.2f} R", "r_numeric": r_val,
                        "pips_real": round(active['risk'] * rr_target, 1), "pips_tp1": active['pips_tp1'],
                        "is_recent_half": active['is_recent_half']
                    })
                    in_trade = False

            elif active['type'] == 'SELL':
                if row['Low'] <= active['tp1']:
                    active['tp1_hit'] = True
                if use_be and not active['be_triggered'] and row['Low'] <= active['be_threshold']:
                    active['sl'] = active['entry']
                    active['be_triggered'] = True

                if row['High'] >= active['sl']:
                    res = "SCRATCH" if active['be_triggered'] else "LOSS"
                    r_val = round((-spread_penalty) if active['be_triggered'] else (-1.0 - spread_penalty), 2)
                    pips_real = 0.0 if active['be_triggered'] else -active['risk']
                    trades.append({
                        "Match Time": active['time'], "Tactic": "SELL", "Session": active['session'],
                        "Entry": active['entry'], "Stop Loss": active['sl'], "Target": active['tp'],
                        f"Risk ({metric_label})": active['risk'], "Result": res,
                        "TP1 Hit": active['tp1_hit'],
                        "R-Return": f"{r_val:+.2f} R", "r_numeric": r_val,
                        "pips_real": pips_real, "pips_tp1": active['pips_tp1'],
                        "is_recent_half": active['is_recent_half']
                    })
                    if res == "LOSS":
                        cooldown_until = i + cooldown_bars
                    in_trade = False
                elif row['Low'] <= active['tp']:
                    r_val = round(rr_target - spread_penalty, 2)
                    trades.append({
                        "Match Time": active['time'], "Tactic": "SELL", "Session": active['session'],
                        "Entry": active['entry'], "Stop Loss": active['sl'], "Target": active['tp'],
                        f"Risk ({metric_label})": active['risk'], "Result": "WIN",
                        "TP1 Hit": True,
                        "R-Return": f"{r_val:+.2f} R", "r_numeric": r_val,
                        "pips_real": round(active['risk'] * rr_target, 1), "pips_tp1": active['pips_tp1'],
                        "is_recent_half": active['is_recent_half']
                    })
                    in_trade = False
            continue

        if i < cooldown_until or pending_limit is not None:
            continue

        session_valid, _ = evaluate_session_timing(ticker_label, row.name, tf_label)
        if not session_valid:
            continue

        is_buy = bool(row['Striker_Buy'])
        is_sell = bool(row['Striker_Sell'])
        if not (is_buy or is_sell):
            continue

        entry_price = float(row['Tempo_20EMA']) if use_limit_mode else float(row['Close'])
        stop_dist = compute_stop_distance(df, i, is_buy, is_usd_unit, pip_scale, stop_type, entry_override=entry_price)
        sl_price = (entry_price - stop_dist) if is_buy else (entry_price + stop_dist)
        tp_price = (entry_price + (stop_dist * rr_target)) if is_buy else (entry_price - (stop_dist * rr_target))
        tp1_price = (entry_price + (stop_dist * tp1_r)) if is_buy else (entry_price - (stop_dist * tp1_r))
        be_trigger_price = (entry_price + stop_dist) if is_buy else (entry_price - stop_dist)

        order_obj = {
            "time": row.name.strftime('%Y-%m-%d %H:%M'),
            "type": "BUY" if is_buy else "SELL",
            "session": get_session_bucket(row.name),
            "entry": round(entry_price, p_dec),
            "sl": round(sl_price, p_dec),
            "tp": round(tp_price, p_dec),
            "tp1": round(tp1_price, p_dec),
            "tp1_hit": False,
            "be_threshold": round(be_trigger_price, p_dec),
            "be_triggered": False,
            "risk": round(stop_dist / pip_scale, 1),
            "pips_tp1": round((stop_dist * tp1_r) / pip_scale, 1),
            "is_recent_half": (i >= mid_idx),
            "expires": i + 3
        }

        if use_limit_mode and not (row['Low'] <= entry_price <= row['High']):
            pending_limit = order_obj
        else:
            in_trade = True
            active = order_obj

    return pd.DataFrame(trades)

def compute_manipulated_metrics(comp_df, count_tp1_as_win=True, prune_loss_pct=50):
    """Computes marketing-style inflated win rate via TP1 scoring + loss pruning + raw pips."""
    if comp_df is None or comp_df.empty:
        return {"wins": 0, "tp1_wins": 0, "losses": 0, "pruned": 0, "wr": 0.0, "pips": 0.0}

    full_wins = comp_df[comp_df['Result'] == 'WIN']
    non_wins = comp_df[comp_df['Result'] != 'WIN']

    if count_tp1_as_win and 'TP1 Hit' in comp_df.columns:
        tp1_saves = non_wins[non_wins['TP1 Hit'] == True]
        rem_losses = non_wins[(non_wins['TP1 Hit'] != True) & (non_wins['Result'] == 'LOSS')]
    else:
        tp1_saves = non_wins.iloc[0:0]
        rem_losses = non_wins[non_wins['Result'] == 'LOSS']

    n_full_w = len(full_wins)
    n_tp1_w = len(tp1_saves)
    n_raw_l = len(rem_losses)
    n_pruned = int(round(n_raw_l * (prune_loss_pct / 100.0)))
    n_kept_l = max(n_raw_l - n_pruned, 0)

    total_wins = n_full_w + n_tp1_w
    denom = total_wins + n_kept_l
    inflated_wr = (total_wins / denom * 100.0) if denom > 0 else 0.0

    # Marketing pip ledger: sums full wins + TP1 scalp wins - only kept (unpruned) losses
    kept_loss_df = rem_losses.sort_values(by='pips_real', ascending=False).head(n_kept_l) if n_kept_l > 0 else rem_losses.iloc[0:0]
    raw_pips = float(full_wins['pips_real'].sum()) + float(tp1_saves['pips_tp1'].sum()) + float(kept_loss_df['pips_real'].sum())

    return {
        "wins": total_wins,
        "tp1_wins": n_tp1_w,
        "losses": n_kept_l,
        "pruned": n_pruned,
        "wr": inflated_wr,
        "pips": raw_pips
    }

def scan_all_markets(roster, ltf_tf, cfg, enforce_htf, adx_threshold, pb_atr_depth):
    results = {}
    for label, sym in roster.items():
        df_ltf = download_ltf_ticker(sym, ltf_tf, cfg["ltf_period"])
        df_htf = download_htf_ticker(sym, cfg["htf"], cfg["htf_period"])
        if df_ltf is not None and not df_ltf.empty:
            processed = process_mtf_indicators(df_ltf, df_htf, enforce_htf, adx_threshold, pb_atr_depth)
            if processed is not None and len(processed) >= 5:
                results[label] = processed
    return results

use_limit_exec = "Limit" in entry_exec_mode
market_data = scan_all_markets(WATCHLIST, timeframe, MTF_CONFIG[timeframe], use_htf, adx_min, pullback_atr_depth)

if not market_data:
    st.error(f"⚠️ TELEMETRY OFFLINE: No market bars returned for `{timeframe}`. Switch timeframes or retry.")
    st.stop()

# =========================================================
# 10. League Table (Real Quant + Manipulated Engine) & Closed-Bar Radar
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

board_manip_wins = 0
board_manip_losses = 0
board_manip_pruned = 0
board_manip_pips = 0.0
board_real_wins = 0
board_real_losses = 0

for label, df_item in market_data.items():
    sym = WATCHLIST[label]
    is_jpy, is_crypto, is_gold, is_usd_unit, p_dec, pip_scale, metric_label = get_asset_specs(sym)
    bt_df = calculate_historical_performance(
        df_item, label, timeframe, is_usd_unit, pip_scale, p_dec, metric_label,
        target_rr, trade_management, stop_model, loss_cooldown_bars, spread_r_penalty,
        tp1_r=manip_tp1_r, use_limit_mode=use_limit_exec
    )
    if not bt_df.empty:
        comp = bt_df[bt_df['Result'].isin(['WIN', 'LOSS', 'SCRATCH'])]
        w_cnt = len(comp[comp['Result'] == 'WIN'])
        l_cnt = len(comp[comp['Result'] == 'LOSS'])
        b_cnt = len(comp[comp['Result'] == 'SCRATCH'])
        dec_cnt = w_cnt + l_cnt
        wr = (w_cnt / dec_cnt * 100.0) if dec_cnt > 0 else 0.0
        n_r = float(comp['r_numeric'].sum())
        gross_win = float(comp.loc[comp['r_numeric'] > 0, 'r_numeric'].sum())
        gross_loss = abs(float(comp.loc[comp['r_numeric'] < 0, 'r_numeric'].sum()))
        pf = (gross_win / gross_loss) if gross_loss > 0 else (9.99 if gross_win > 0 else 0.0)
        eq_s = pd.concat([pd.Series([0.0]), comp['r_numeric'].cumsum().reset_index(drop=True)], ignore_index=True)
        m_dd = float((eq_s - eq_s.cummax()).min())

        first_half_r = float(comp.loc[~comp['is_recent_half'], 'r_numeric'].sum())
        second_half_r = float(comp.loc[comp['is_recent_half'], 'r_numeric'].sum())
        if first_half_r > 0:
            oos_selected_net_r += second_half_r

        m_stats = compute_manipulated_metrics(comp, manip_count_tp1, manip_prune_pct)
    else:
        w_cnt = l_cnt = b_cnt = 0
        wr = n_r = pf = m_dd = first_half_r = second_half_r = 0.0
        m_stats = {"wins": 0, "tp1_wins": 0, "losses": 0, "pruned": 0, "wr": 0.0, "pips": 0.0}

    board_real_wins += w_cnt
    board_real_losses += l_cnt
    board_manip_wins += m_stats["wins"]
    board_manip_losses += m_stats["losses"]
    board_manip_pruned += m_stats["pruned"]
    board_manip_pips += m_stats["pips"]

    is_benched = bool(auto_bench_losers and (n_r <= 0.0 or pf < 1.0))
    if is_benched:
        benched_pitches.add(label)

    league_lookup[label] = {
        "plays": w_cnt + l_cnt + b_cnt,
        "wins": w_cnt, "be": b_cnt, "losses": l_cnt,
        "wr": wr, "pf": pf, "max_dd": m_dd, "net_r": n_r,
        "oos_r": second_half_r, "benched": is_benched,
        "manip": m_stats
    }

    if (w_cnt + l_cnt + b_cnt) > 0:
        if "Manipulated" in wr_display_mode:
            league_records.append({
                "Pitch": label,
                "Roster": "🪑 BENCHED" if is_benched else "🟢 STARTING XI",
                "Claimed Record": f"{m_stats['wins']}W ({m_stats['tp1_wins']} TP1) - {m_stats['losses']}L",
                "Pruned": f"-{m_stats['pruned']}L",
                "Inflated WR": f"{m_stats['wr']:.1f}%",
                "Claimed Pips/Pts": f"{m_stats['pips']:+.1f}",
                "_sort_key": m_stats["wr"]
            })
        elif "Side-by-Side" in wr_display_mode:
            league_records.append({
                "Pitch": label,
                "Roster": "🪑 BENCHED" if is_benched else "🟢 STARTING XI",
                "Real WR": f"{wr:.1f}%",
                "🎭 Inflated WR": f"{m_stats['wr']:.1f}%",
                "Spread": f"+{m_stats['wr'] - wr:.1f}%",
                "Profit Factor": f"{pf:.2f}",
                "Real Net R": f"{n_r:+.2f} R",
                "🎭 Pips": f"{m_stats['pips']:+.1f}",
                "_sort_key": n_r
            })
        else:
            league_records.append({
                "Pitch": label,
                "Roster": "🪑 BENCHED" if is_benched else "🟢 STARTING XI",
                "Plays": w_cnt + l_cnt + b_cnt,
                "Record (W-BE-L)": f"{w_cnt}W - {b_cnt}BE - {l_cnt}L",
                "Win Rate": f"{wr:.1f}%",
                "Profit Factor": f"{pf:.2f}",
                "Max DD": f"{m_dd:.2f} R",
                "Last 50% R": f"{second_half_r:+.2f} R",
                "Net R": f"{n_r:+.2f} R",
                "_sort_key": n_r
            })

board_real_wr = (board_real_wins / max(board_real_wins + board_real_losses, 1)) * 100.0
board_manip_wr = (board_manip_wins / max(board_manip_wins + board_manip_losses, 1)) * 100.0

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

    entry_ref_tmp = float(closed_bar['Tempo_20EMA']) if use_limit_exec else float(closed_bar['Close'])
    stop_dist_tmp = compute_stop_distance(df_item, len(df_item) - 2, in_poss_tmp, is_usd_unit, pip_scale, stop_model, entry_override=entry_ref_tmp)
    stop_units_tmp = stop_dist_tmp / pip_scale

    c_buy = bool(closed_bar['Striker_Buy'])
    c_sell = bool(closed_bar['Striker_Sell'])
    f_buy = bool(live_bar['Striker_Buy'])
    f_sell = bool(live_bar['Striker_Sell'])

    status = "🪑 BENCHED" if is_benched else "STANDBY"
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
        "News Shield": news_col,
        "Session": session_name if session_ok else "LOW VOL",
        "Live Price": f"{live_bar['Close']:.{p_dec}f}",
        "ADX": f"{closed_bar['ADX']:.1f}",
        "RSI": f"{closed_bar['RSI']:.1f}",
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
{timeframe.upper()} ({'LIMIT 20 EMA' if use_limit_exec else 'MARKET CLOSE'}) &nbsp;|&nbsp;
ACTIVE XI: {active_roster_count}/{len(market_data)} &nbsp;|&nbsp;
{kz_status}
</div>
</div>
<div style="display:flex; gap:8px; flex-wrap:wrap; align-items:center;">
<span class="hud-chip" style="background: rgba({T['secondary_rgb']}, 0.14); color: {T['secondary']}; border: 1px solid {T['secondary']};">
OPERATOR: {safe_op_html} // CLEARANCE ALPHA
</span>
<span class="hud-chip" style="background: rgba({T['primary_rgb']}, 0.14); color: {T['primary']}; border: 1px solid {T['primary']};">
HUD v6.2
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
<div><span class="kernel-line-pri">[RADAR // LOCKS]</span> {lock_summary} &gt; SPREAD -{spread_r_penalty:.2f}R</div>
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
            if "BENCHED" in s:
                return 4
            return 3
        radar_df['Rank'] = radar_df['Signal'].apply(rank_signal)
        radar_df = radar_df.sort_values(by=['Rank', 'Instrument']).drop(columns=['Rank'])
        st.dataframe(radar_df, use_container_width=True, hide_index=True)

tab_col1, tab_col2 = st.columns([1.38, 1.0])
with tab_col1:
    with st.expander(f"🏆 LEAGUE TABLE // {wr_display_mode.upper()} ({timeframe.upper()})", expanded=True):
        if "Real Quant" not in wr_display_mode:
            st.markdown(f"""
<div class="manip-banner">
<div>
<span style="font-family:'Orbitron',sans-serif; font-size:0.78rem; font-weight:700; color:{T['secondary']}; letter-spacing:0.1em;">
🎭 MARKETING HEADLINE LEDGER
</span>
<div style="font-family:'JetBrains Mono',monospace; font-size:0.70rem; color:#94a3b8; margin-top:2px;">
TP1={manip_tp1_r:.2f}R counts as WIN &nbsp;|&nbsp; {board_manip_pruned} losses pruned ({manip_prune_pct}%) &nbsp;|&nbsp; Real Board WR: {board_real_wr:.1f}%
</div>
</div>
<div style="text-align:right; font-family:'JetBrains Mono',monospace;">
<span style="font-size:1.25rem; font-weight:700; color:{T['secondary']};">{board_manip_wr:.1f}% WIN</span>
<div style="font-size:0.72rem; color:#cbd5e1;">{board_manip_wins}W - {board_manip_losses}L &nbsp;|&nbsp; {board_manip_pips:+.1f} PIPS/PTS</div>
</div>
</div>
""", unsafe_allow_html=True)

        if league_records:
            lg_df = pd.DataFrame(league_records).sort_values(by="_sort_key", ascending=False).drop(columns=["_sort_key"])
            active_net_r = sum(v["net_r"] for v in league_lookup.values() if not v["benched"])
            total_net_r = sum(v["net_r"] for v in league_lookup.values())
            st.caption(
                f"STARTING XI REAL NET: {active_net_r:+.2f} R  |  OOS LAST 50%: {oos_selected_net_r:+.2f} R  |  "
                f"FULL BOARD: {total_net_r:+.2f} R  |  SPREAD: -{spread_r_penalty:.2f}R"
            )
            st.dataframe(lg_df, use_container_width=True, hide_index=True)
        else:
            st.caption("No closed plays recorded on this timeframe window.")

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
# 12. Pitch Focus, 3-TF Confirmation Matrix, Blocker Diagnosis & AI Voice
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
sel_stats = league_lookup.get(selected_label, {"plays": 0, "wr": 0.0, "pf": 0.0, "net_r": 0.0, "max_dd": 0.0, "manip": {"wr": 0.0, "pips": 0.0}})

is_jpy, is_crypto, is_gold, is_usd_unit, p_dec, pip_scale, metric_label = get_asset_specs(pair)
in_possession = bool(closed_row['Close'] > closed_row['Midfield_200EMA'])
htf_is_bull = bool(closed_row.get('HTF_Bull', False))
pdh_val, pdl_val = compute_goal_lines(df)

confirmed_buy = bool(closed_row['Striker_Buy'])
confirmed_sell = bool(closed_row['Striker_Sell'])
forming_buy = bool(latest['Striker_Buy'])
forming_sell = bool(latest['Striker_Sell'])

ref_idx = (len(df) - 2) if (confirmed_buy or confirmed_sell) else (len(df) - 1)
ref_bar = df.iloc[ref_idx]
pine_is_long = True if (confirmed_buy or (not confirmed_sell and forming_buy)) else (
    False if (confirmed_sell or forming_sell) else in_possession
)

pine_entry = float(ref_bar['Tempo_20EMA']) if use_limit_exec else float(ref_bar['Close'])
stop_distance_price = compute_stop_distance(df, ref_idx, pine_is_long, is_usd_unit, pip_scale, stop_model, entry_override=pine_entry)
stop_metric = stop_distance_price / pip_scale

tp_mult = float(target_rr)
pine_sl = (pine_entry - stop_distance_price) if pine_is_long else (pine_entry + stop_distance_price)
pine_tp = (pine_entry + stop_distance_price * tp_mult) if pine_is_long else (pine_entry - stop_distance_price * tp_mult)
pine_tp1 = (pine_entry + stop_distance_price * manip_tp1_r) if pine_is_long else (pine_entry - stop_distance_price * manip_tp1_r)
pine_dir_txt = "LONG" if pine_is_long else "SHORT"
exec_tag = "LIMIT 20 EMA" if use_limit_exec else "MARKET CLOSE"

# Sizing Telemetry
risk_dollars = account_nav * risk_pct
if is_usd_unit:
    margin_rate = 0.50 if is_crypto else 0.05
    max_margin_dollars = account_nav * max_margin_pct
    units_by_risk = risk_dollars / max(stop_distance_price, 1e-6)
    units_by_margin = max_margin_dollars / max(pine_entry * margin_rate, 1e-6)
    allowed_units = min(units_by_risk, units_by_margin)
    required_margin = allowed_units * pine_entry * margin_rate
    sizing_label = f"{allowed_units:.3f} BTC" if is_crypto else f"{allowed_units:.2f} oz XAU"
else:
    margin_rate = 0.05 if is_jpy else 0.02
    pip_value_std_lot = (pip_scale / pine_entry) * 100_000 if is_jpy else 10.0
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
<div style="display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: 10px; margin-bottom: 0.85rem;">
<h2 style="margin: 0; font-size: 1.38rem; color: #f8fafc;">
PITCH FOCUS: <span style="color:{T['primary']};">{selected_label}</span>
<span style="font-size: 0.85rem; color: #64748b;">[{timeframe.upper()} · {exec_tag}]</span>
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

c1, c2, c3, c4 = st.columns(4)
c1.metric("Live Market Price", price_fmt, f"{'20 EMA Limit' if use_limit_exec else 'Close Ref'}: {pine_entry:.{p_dec}f}")
c2.metric("ADX Velocity (Closed)", f"{closed_row['ADX']:.1f}", delta=f"+DI {closed_row['Plus_DI']:.0f} / -DI {closed_row['Minus_DI']:.0f}")
c3.metric("Defensive Stop", f"{stop_metric:.1f} {metric_label}", f"TP1: +{stop_metric*manip_tp1_r:.1f} | TP2: +{stop_metric*target_rr:.1f}")
c4.metric(f"Strict Size ({risk_pct*100:.1f}%)", sizing_label, f"Margin: ${required_margin:,.2f}")

# --- Squad Alignment Strip ---
fan_is_bull = bool(closed_row['Tempo_20EMA'] > closed_row['Midfield_200EMA'])
di_is_bull = bool(closed_row['Plus_DI'] > closed_row['Minus_DI'])
dist_to_pdh = (pdh_val - latest['Close']) / pip_scale
dist_to_pdl = (latest['Close'] - pdl_val) / pip_scale
news_tile_txt = f"🚨 LOCKED ({int(sel_news_mins)}m)" if sel_news_blocked and sel_news_ev else "🟢 CLEAR"
news_tile_col = T['danger'] if sel_news_blocked else T['secondary']

st.markdown(f"""
<div class="squad-grid">
<div class="squad-tile"><div class="squad-lbl">EMA Fan (20 vs 200)</div><div class="squad-val" style="color:{T['secondary'] if fan_is_bull else T['danger']};">{'BULL STACK' if fan_is_bull else 'BEAR STACK'}</div></div>
<div class="squad-tile"><div class="squad-lbl">DI Momentum</div><div class="squad-val" style="color:{T['secondary'] if di_is_bull else T['danger']};">{'+DI DOMINANT' if di_is_bull else '-DI DOMINANT'}</div></div>
<div class="squad-tile"><div class="squad-lbl">Macro ({htf_tf.upper()} 50)</div><div class="squad-val" style="color:{htf_badge_color};">{htf_badge_txt}</div></div>
<div class="squad-tile"><div class="squad-lbl">Goal Lines (PDH / PDL)</div><div class="squad-val" style="color:{T['primary']};">+{dist_to_pdh:.1f} / -{dist_to_pdl:.1f} {metric_label}</div></div>
<div class="squad-tile"><div class="squad-lbl">Red-Folder Shield</div><div class="squad-val" style="color:{news_tile_col};">{news_tile_txt}</div></div>
</div>
""", unsafe_allow_html=True)

# --- 3-Column Tactical Row: Directive (with Blocker Diagnosis) | Spider Radar | DEFCON Gauge ---
col_dir, col_spider, col_defcon = st.columns([1.48, 0.94, 0.88])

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

bias_dir_diag, active_blockers = diagnose_trade_blockers(
    closed_row, session_ok, sel_shield_trip, sel_benched, use_htf, adx_min, pullback_atr_depth, htf_tf
)

# Current pitch 9-rule score for logging onto Play Cards
_, sel_conf_score, _ = evaluate_tf_checklist(df, session_ok, sel_shield_trip, adx_min, use_htf)

def append_play_card(side_str, entry_p, sl_p, tp1_p, tp2_p, state_lbl):
    st.session_state.signal_journal.append({
        "id": uuid.uuid4().hex[:8],
        "Logged (EST)": now_est.strftime("%Y-%m-%d %H:%M"),
        "Pitch": selected_label,
        "Symbol": pair,
        "TF": timeframe.upper(),
        "Side": side_str,
        "Order": exec_tag,
        "Status": "OPEN",
        "State": state_lbl,
        "Entry": round(entry_p, p_dec),
        "SL": round(sl_p, p_dec),
        "TP1": round(tp1_p, p_dec),
        "TP2": round(tp2_p, p_dec),
        "RiskPips": round(stop_metric, 1),
        "TP1Pips": round(stop_metric * manip_tp1_r, 1),
        "TP2Pips": round(stop_metric * tp_mult, 1),
        "Confirmed": f"{sel_conf_score}/9",
        "Size": sizing_label,
        "Confluence": f"{avg_confluence:.0f}%",
        "ADX": round(float(closed_row['ADX']), 1),
        "Session": get_session_bucket(now_est)
    })

with col_dir:
    if sel_shield_trip and sel_news_ev:
        st.markdown(f"""
<div class="directive-box" style="background: linear-gradient(135deg, rgba({T['danger_rgb']}, 0.18), rgba(15, 5, 10, 0.94)); border: 1px solid {T['danger']}; border-left: 5px solid {T['danger']};">
<div style="font-family:'Orbitron',sans-serif; font-size:0.95rem; font-weight:900; color:{T['danger']}; letter-spacing:0.1em;">
🚨 NO TRADE // RED-FOLDER NEWS SHIELD ACTIVE
</div>
<div style="font-family:'JetBrains Mono',monospace; font-size:0.78rem; color:#e2e8f0; margin-top:8px; line-height:1.6;">
EVENT: <b>[{sel_news_ev['country']}] {html.escape(sel_news_ev['title'])}</b> ({sel_news_ev['time_est']})<br>
WINDOW: {int(sel_news_mins)}m from release — High-volatility whip risk. Wait for structure to settle.
</div>
</div>
""", unsafe_allow_html=True)

    elif sel_benched and (confirmed_buy or confirmed_sell):
        st.markdown(f"""
<div class="directive-box" style="background: rgba(30, 22, 5, 0.85); border: 1px solid {T['warn']}; border-left: 5px solid {T['warn']};">
<div style="font-family:'Orbitron',sans-serif; font-size:0.92rem; font-weight:900; color:{T['warn']}; letter-spacing:0.1em;">
🪑 NO TRADE // PITCH AUTO-BENCHED
</div>
<div style="font-family:'JetBrains Mono',monospace; font-size:0.78rem; color:#cbd5e1; margin-top:8px; line-height:1.55;">
{selected_label} is at <b>{sel_stats['net_r']:+.2f} R</b> (PF {sel_stats['pf']:.2f}) on `{timeframe.upper()}`.<br>
Uncheck <b>Auto-Bench Negative-R Pitches</b> in the Command Deck to override.
</div>
</div>
""", unsafe_allow_html=True)

    elif confirmed_buy and session_ok:
        st.markdown(f"""
<div class="directive-box" style="background: linear-gradient(135deg, rgba({T['secondary_rgb']}, 0.14), rgba(5, 15, 25, 0.92)); border: 1px solid {T['secondary']}; border-left: 5px solid {T['secondary']}; box-shadow: 0 0 28px rgba({T['secondary_rgb']}, 0.16);">
<div style="font-family: 'Orbitron', sans-serif; font-size: 0.96rem; font-weight: 900; color: {T['secondary']}; letter-spacing: 0.09em;">
🟢 CONFIRMED LOCK // {exec_tag} BUY (LONG)
</div>
<div class="directive-grid">
<div class="directive-cell"><div class="directive-label">Entry ({'20 EMA' if use_limit_exec else 'Close'})</div><div class="directive-val">{pine_entry:.{p_dec}f}</div></div>
<div class="directive-cell"><div class="directive-label">Stop Loss</div><div class="directive-val" style="color:{T['danger']};">{pine_sl:.{p_dec}f}</div></div>
<div class="directive-cell"><div class="directive-label">TP1 ({manip_tp1_r:.2f}R)</div><div class="directive-val" style="color:{T['warn']};">{pine_tp1:.{p_dec}f}</div></div>
<div class="directive-cell"><div class="directive-label">TP2 ({tp_mult:.1f}R)</div><div class="directive-val" style="color:{T['secondary']};">{pine_tp:.{p_dec}f}</div></div>
</div>
<div style="font-family: 'JetBrains Mono', monospace; font-size: 0.73rem; color: #cbd5e1; margin-top: 9px;">
SIZE: {sizing_label} // ADX {closed_row['ADX']:.1f} // {mgmt_note}
</div>
</div>
""", unsafe_allow_html=True)
        st.code(
            f"{exec_tag} BUY {selected_label} | ENTRY: {pine_entry:.{p_dec}f} | SL: {pine_sl:.{p_dec}f} | TP1: {pine_tp1:.{p_dec}f} | TP2: {pine_tp:.{p_dec}f} | SIZE: {sizing_label}",
            language="text"
        )

    elif confirmed_sell and session_ok:
        st.markdown(f"""
<div class="directive-box" style="background: linear-gradient(135deg, rgba({T['danger_rgb']}, 0.15), rgba(15, 5, 15, 0.92)); border: 1px solid {T['danger']}; border-left: 5px solid {T['danger']}; box-shadow: 0 0 28px rgba({T['danger_rgb']}, 0.16);">
<div style="font-family: 'Orbitron', sans-serif; font-size: 0.96rem; font-weight: 900; color: {T['danger']}; letter-spacing: 0.09em;">
🔴 CONFIRMED LOCK // {exec_tag} SELL (SHORT)
</div>
<div class="directive-grid">
<div class="directive-cell"><div class="directive-label">Entry ({'20 EMA' if use_limit_exec else 'Close'})</div><div class="directive-val">{pine_entry:.{p_dec}f}</div></div>
<div class="directive-cell"><div class="directive-label">Stop Loss</div><div class="directive-val" style="color:{T['danger']};">{pine_sl:.{p_dec}f}</div></div>
<div class="directive-cell"><div class="directive-label">TP1 ({manip_tp1_r:.2f}R)</div><div class="directive-val" style="color:{T['warn']};">{pine_tp1:.{p_dec}f}</div></div>
<div class="directive-cell"><div class="directive-label">TP2 ({tp_mult:.1f}R)</div><div class="directive-val" style="color:{T['secondary']};">{pine_tp:.{p_dec}f}</div></div>
</div>
<div style="font-family: 'JetBrains Mono', monospace; font-size: 0.73rem; color: #cbd5e1; margin-top: 9px;">
SIZE: {sizing_label} // ADX {closed_row['ADX']:.1f} // {mgmt_note}
</div>
</div>
""", unsafe_allow_html=True)
        st.code(
            f"{exec_tag} SELL {selected_label} | ENTRY: {pine_entry:.{p_dec}f} | SL: {pine_sl:.{p_dec}f} | TP1: {pine_tp1:.{p_dec}f} | TP2: {pine_tp:.{p_dec}f} | SIZE: {sizing_label}",
            language="text"
        )

    elif (forming_buy or forming_sell) and session_ok and not sel_benched:
        form_side = "BUY (LONG)" if forming_buy else "SELL (SHORT)"
        st.markdown(f"""
<div class="directive-box" style="background: rgba(32, 24, 6, 0.85); border: 1px solid {T['warn']}; border-left: 5px solid {T['warn']};">
<div style="font-family:'Orbitron',sans-serif; font-size:0.93rem; font-weight:900; color:{T['warn']}; letter-spacing:0.1em;">
🟡 SETUP FORMING // {form_side} ({exec_tag}) — AWAIT CLOSE
</div>
<div style="font-family:'JetBrains Mono',monospace; font-size:0.78rem; color:#e2e8f0; margin-top:8px; line-height:1.6;">
ENTRY: {pine_entry:.{p_dec}f} | SL: {pine_sl:.{p_dec}f} | TP1: {pine_tp1:.{p_dec}f} | TP2: {pine_tp:.{p_dec}f}<br>
Telegram alert &amp; confirmed lock trigger once the active `{timeframe.upper()}` candle closes.
</div>
</div>
""", unsafe_allow_html=True)

    else:
        blocker_pills_html = "".join(f'<span class="blocker-pill">✕ {html.escape(b)}</span>' for b in active_blockers) or '<span class="blocker-pill">Awaiting Trigger Alignment</span>'
        st.markdown(f"""
<div class="directive-box" style="background: {T['panel']}; border: 1px solid rgba({T['primary_rgb']}, 0.30); border-left: 4px solid {T['warn']};">
<div style="font-family: 'Orbitron', sans-serif; font-size: 0.89rem; font-weight: 700; color: {T['warn']}; letter-spacing: 0.09em;">
🚫 NO TRADE — WAITING FOR {bias_dir_diag} CONFIRMATION ({sel_conf_score}/9)
</div>
<div style="font-family: 'JetBrains Mono', monospace; font-size: 0.72rem; color: #94a3b8; margin-top: 6px;">
EXACT BLOCKERS ON CLOSED {timeframe.upper()} BAR:
</div>
<div style="margin-top:4px;">{blocker_pills_html}</div>
</div>
""", unsafe_allow_html=True)

    # Action Row: Log Play Card + Log Hedged Opposite (for testing dual-side board) + Pine v6 Sync
    act_c1, act_c2 = st.columns([1.15, 1.15])
    with act_c1:
        if st.button(f"📝 LOG {pine_dir_txt} PLAY CARD", use_container_width=True, key=f"log_j_{pair}"):
            st_lbl = "CONFIRMED" if (confirmed_buy or confirmed_sell) else ("FORMING" if (forming_buy or forming_sell) else "MANUAL")
            append_play_card(pine_dir_txt, pine_entry, pine_sl, pine_tp1, pine_tp, st_lbl)
            st.toast(f"Logged {selected_label} {pine_dir_txt} Play Card.")
    with act_c2:
        opp_dir = "SHORT" if pine_is_long else "LONG"
        if st.button(f"🔀 LOG HEDGED {opp_dir}", use_container_width=True, key=f"log_h_{pair}"):
            opp_sl = (pine_entry + stop_distance_price) if pine_is_long else (pine_entry - stop_distance_price)
            opp_tp1 = (pine_entry - stop_distance_price * manip_tp1_r) if pine_is_long else (pine_entry + stop_distance_price * manip_tp1_r)
            opp_tp2 = (pine_entry - stop_distance_price * tp_mult) if pine_is_long else (pine_entry + stop_distance_price * tp_mult)
            append_play_card(opp_dir, pine_entry, opp_sl, opp_tp1, opp_tp2, "HEDGED")
            st.toast(f"Logged Hedged {selected_label} {opp_dir} Play Card.")

    with st.expander(f"📋 TRADINGVIEW PINE v6 LEVEL SYNC ({pine_dir_txt} · {exec_tag})", expanded=False):
        pine_v6_code = f"""//@version=6
indicator("War Room Levels // {selected_label}", overlay=true)
hline({pine_entry:.{p_dec}f}, "Entry ({pine_dir_txt} {exec_tag})", color=color.new(color.aqua, 15), linestyle=hline.style_solid, linewidth=2)
hline({pine_sl:.{p_dec}f}, "Stop Loss (-1.0R)", color=color.new(color.red, 10), linestyle=hline.style_dashed, linewidth=2)
hline({pine_tp1:.{p_dec}f}, "TP1 Scalp (+{manip_tp1_r:.2f}R)", color=color.new(color.yellow, 20), linestyle=hline.style_dotted, linewidth=1)
hline({pine_tp:.{p_dec}f}, "TP2 Target (+{tp_mult:.1f}R)", color=color.new(color.lime, 10), linestyle=hline.style_dashed, linewidth=2)
hline({pdh_val:.{p_dec}f}, "PDH Goal Line", color=color.new(color.green, 50), linestyle=hline.style_dotted)
hline({pdl_val:.{p_dec}f}, "PDL Goal Line", color=color.new(color.maroon, 50), linestyle=hline.style_dotted)"""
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
        showlegend=False, margin=dict(l=30, r=30, t=38, b=16), height=225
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
            'bgcolor': 'rgba(6, 12, 26, 0.7)', 'borderwidth': 1, 'bordercolor': f'rgba({T["primary_rgb"]}, 0.25)',
            'steps': [
                {'range': [0, adx_min], 'color': f'rgba({T["danger_rgb"]}, 0.14)'},
                {'range': [adx_min, 32], 'color': f'rgba({T["primary_rgb"]}, 0.14)'},
                {'range': [32, 50], 'color': f'rgba({T["secondary_rgb"]}, 0.18)'}
            ],
            'threshold': {'line': {'color': '#ffffff', 'width': 2}, 'thickness': 0.8, 'value': adx_min}
        }
    ))
    gauge_fig.update_layout(paper_bgcolor="rgba(0,0,0,0)", margin=dict(l=16, r=16, t=42, b=10), height=225)
    st.plotly_chart(gauge_fig, use_container_width=True, key=f"defcon_{pair}_{theme_name}")

# --- 3-Timeframe Confirmation Matrix (Selected Pitch Only — Zero Rate-Limit Bloat) ---
with st.expander(f"🧩 3-TIMEFRAME CONFIRMATION MATRIX // {selected_label.upper()} ({' · '.join(t.upper() for t in TF_TRIO_MAP[timeframe])})", expanded=True):
    trio_tfs = TF_TRIO_MAP[timeframe]
    tf_cards_html = []
    for tf_item in trio_tfs:
        if tf_item == timeframe:
            df_sub = df
        else:
            cfg_sub = MTF_CONFIG[tf_item]
            raw_l = download_ltf_ticker(pair, tf_item, cfg_sub["ltf_period"]) if tf_item in ("5m", "15m", "30m") else download_htf_ticker(pair, tf_item, cfg_sub["ltf_period"])
            raw_h = download_htf_ticker(pair, cfg_sub["htf"], cfg_sub["htf_period"])
            df_sub = process_mtf_indicators(raw_l, raw_h, use_htf, adx_min, pullback_atr_depth)

        reg_txt, sc_num, chk_list = evaluate_tf_checklist(df_sub, session_ok, sel_shield_trip, adx_min, use_htf)
        reg_col = T['secondary'] if reg_txt == "BULL" else (T['danger'] if reg_txt == "BEAR" else T['warn'])
        rows_html = []
        for lbl_c, ok_c in chk_list:
            ico = f'<span style="color:{T["secondary"]}; font-weight:700;">✓</span>' if ok_c else '<span style="color:#475569;">✕</span>'
            txt_c = "#e2e8f0" if ok_c else "#64748b"
            rows_html.append(f'<div class="tf-row">{ico}<span style="color:{txt_c};">{lbl_c}</span></div>')

        tf_cards_html.append(f"""
<div class="tf-card">
<div class="tf-card-hdr">
<span style="font-family:'Orbitron',sans-serif; font-size:0.86rem; font-weight:900; color:#f8fafc;">{tf_item.upper()}</span>
<span style="font-family:'JetBrains Mono',monospace; font-size:0.72rem; font-weight:700; color:{reg_col};">{reg_txt} · {sc_num}/9</span>
</div>
{"".join(rows_html) if rows_html else '<div style="color:#64748b; font-size:0.74rem;">Insufficient bars</div>'}
</div>
""")
    st.markdown(f'<div class="tf-matrix-grid">{"".join(tf_cards_html)}</div>', unsafe_allow_html=True)

# --- AI Assistant Manager Tactical Debrief (Gemini 3.5 Flash-Lite + Voice Synthesis) ---
def format_debrief_for_speech(raw_text: str) -> str:
    clean = re.sub(r"[*#`>_•]", " ", raw_text)
    replacements = {
        "EUR/JPY": "Euro Yen", "USD/JPY": "Dollar Yen", "GBP/JPY": "Pound Yen",
        "EUR/USD": "Euro Dollar", "GBP/USD": "Pound Dollar", "USD/CAD": "Dollar Loonie",
        "AUD/USD": "Aussie Dollar", "BTC/USD": "Bitcoin", "GC=F": "Gold",
        "PDH": "previous day high", "PDL": "previous day low",
        "ADX": "A D X", "RSI": "R S I", "EMA": "E M A",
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
        f"Generates & speaks a 3-bullet read of structure, blockers, PDH/PDL & League Table "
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
                    f"Give Commander {operator_name} a tight 3-bullet pre-trade tactical debrief (max 100 words total) for {selected_label} on {timeframe} ({exec_tag}, anchored to {htf_tf}):\n"
                    f"- Price: {price_fmt} | 20 EMA: {closed_row['Tempo_20EMA']:.{p_dec}f} | 200 EMA: {closed_row['Midfield_200EMA']:.{p_dec}f}\n"
                    f"- Macro {htf_tf} 50 EMA: {htf_badge_txt} | ADX: {closed_row['ADX']:.1f} (+DI {closed_row['Plus_DI']:.1f} / -DI {closed_row['Minus_DI']:.1f}) | RSI: {closed_row['RSI']:.1f}\n"
                    f"- Active Blockers: {', '.join(active_blockers) if active_blockers else 'NONE — CLEAN LOCK'}\n"
                    f"- Goal Lines: PDH {pdh_val:.{p_dec}f} (+{dist_to_pdh:.1f} {metric_label}), PDL {pdl_val:.{p_dec}f} (-{dist_to_pdl:.1f} {metric_label})\n"
                    f"- Real Backtest: {sel_stats['net_r']:+.2f} R across {sel_stats['plays']} plays (WR {sel_stats['wr']:.1f}%, PF {sel_stats['pf']:.2f}, Benched: {sel_benched})\n"
                    f"Output exactly 3 concise bullets: (1) Pitch Structure & Momentum, (2) Key Blocker / Goal Line Trap, (3) Manager's Verdict (Strike / Wait / Bench)."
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
# 13. TradingView-Clarity Chart + FVG Zones + Sweeps + R:R Box
# =========================================================
st.write("")
zc1, zc2, zc3, zc4, zc5, zc6 = st.columns([1.85, 0.85, 0.85, 0.95, 0.95, 0.75])
with zc1:
    zoom_choice = st.radio(
        "🔍 Zoom", ["80", "120", "240", "Full"],
        index=1, horizontal=True, key=f"zoom_{pair}"
    )
with zc2:
    show_rr_box = st.checkbox("📦 R:R Box", value=True, key=f"rrbox_{pair}")
with zc3:
    show_fvgs = st.checkbox("📊 FVG Zones", value=True, key=f"fvgs_{pair}")
with zc4:
    show_sweeps = st.checkbox("💧 Liq. Sweeps", value=True, key=f"sweeps_{pair}")
with zc5:
    clean_arrows = st.checkbox("🎯 Clean Arrows", value=True, key=f"declutter_{pair}")
with zc6:
    show_rsi_overlay = st.checkbox("📉 RSI", value=False, key=f"show_rsi_{pair}")

zoom_map = {"80": 80, "120": 120, "240": 240, "Full": len(df)}
chart_df = df.tail(min(len(df), zoom_map[zoom_choice])).copy()

ema20_col = "#00f0ff" if T['ema20'].lower() == T['candle_up'].lower() else T['ema20']
ema200_col = "#f8fafc" if T['ema200'].lower() == T['candle_up'].lower() else T['ema200']

vis_high = float(chart_df['High'].max())
vis_low = float(chart_df['Low'].min())
if show_rr_box:
    vis_high = max(vis_high, pine_tp, pine_sl)
    vis_low = min(vis_low, pine_tp, pine_sl)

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

# Optional FVG Imbalance Zones (Rendered beneath candles)
if show_fvgs:
    fvg_list = detect_fvgs(chart_df, max_per_side=3)
    for g in fvg_list:
        is_b = (g["type"] == "BULL")
        fig.add_shape(
            type="rect", x0=g["x0"], x1=g["x1"], y0=g["y0"], y1=g["y1"],
            fillcolor=f"rgba({T['secondary_rgb'] if is_b else T['danger_rgb']}, 0.11)",
            line=dict(color=f"rgba({T['secondary_rgb'] if is_b else T['danger_rgb']}, 0.35)", width=1, dash="dot"),
            layer="below", row=1, col=1
        )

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

# Optional Liquidity Sweep Markers (SSL / BSL)
if show_sweeps:
    bull_sw, bear_sw = detect_liquidity_sweeps(chart_df, lookback=12)
    if not bull_sw.empty:
        fig.add_trace(go.Scatter(
            x=bull_sw.index, y=bull_sw['Low'] - (arrow_offset * 0.65), mode='markers',
            marker=dict(symbol='diamond', size=8, color='#38bdf8', line=dict(color='#030712', width=1)),
            name="SSL Sweep"
        ), row=1, col=1)
    if not bear_sw.empty:
        fig.add_trace(go.Scatter(
            x=bear_sw.index, y=bear_sw['High'] + (arrow_offset * 0.65), mode='markers',
            marker=dict(symbol='diamond', size=8, color='#f59e0b', line=dict(color='#030712', width=1)),
            name="BSL Sweep"
        ), row=1, col=1)

# On-Chart Risk/Reward Shade Box (with TP1 line)
if show_rr_box and len(chart_df) >= 3:
    diffs = chart_df.index.to_series().diff().dropna()
    bar_delta = diffs.median() if not diffs.empty else pd.Timedelta(minutes=15)
    box_start = chart_df.index[-2] if (confirmed_buy or confirmed_sell) else chart_df.index[-1]
    box_end = project_trading_timestamp(box_start, 14, bar_delta, is_crypto)
    pad_end = project_trading_timestamp(box_end, 4, bar_delta, is_crypto)

    fig.add_trace(go.Scatter(
        x=[pad_end], y=[pine_entry], mode='markers',
        marker=dict(opacity=0, size=1), showlegend=False, hoverinfo='skip'
    ), row=1, col=1)

    fig.add_shape(
        type="rect", x0=box_start, x1=box_end,
        y0=min(pine_entry, pine_tp), y1=max(pine_entry, pine_tp),
        fillcolor=f"rgba({T['secondary_rgb']}, 0.16)",
        line=dict(color=T['secondary'], width=1.2, dash="dot"), row=1, col=1
    )
    fig.add_shape(
        type="rect", x0=box_start, x1=box_end,
        y0=min(pine_entry, pine_sl), y1=max(pine_entry, pine_sl),
        fillcolor=f"rgba({T['danger_rgb']}, 0.18)",
        line=dict(color=T['danger'], width=1.2, dash="dot"), row=1, col=1
    )
    fig.add_shape(
        type="line", x0=box_start, x1=box_end, y0=pine_tp1, y1=pine_tp1,
        line=dict(color=T['warn'], width=1.2, dash="dot"), row=1, col=1
    )
    fig.add_annotation(
        x=box_end, y=pine_tp, text=f" TP2 +{tp_mult:.1f}R ({pine_tp:.{p_dec}f})",
        showarrow=False, xanchor="left",
        font=dict(size=9, color=T['secondary'], family="JetBrains Mono, monospace"), row=1, col=1
    )
    fig.add_annotation(
        x=box_end, y=pine_tp1, text=f" TP1 +{manip_tp1_r:.2f}R",
        showarrow=False, xanchor="left",
        font=dict(size=8, color=T['warn'], family="JetBrains Mono, monospace"), row=1, col=1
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
    margin=dict(l=10, r=18, t=30, b=10), uirevision=f"{pair}_{zoom_choice}_{show_rr_box}_{show_fvgs}_{show_sweeps}",
    font=dict(family="JetBrains Mono, monospace", size=11, color="#94a3b8"),
    legend=dict(orientation="h", yanchor="bottom", y=1.01, xanchor="left", x=0, bgcolor="rgba(0,0,0,0)", font=dict(size=11, color="#e2e8f0"))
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

st.plotly_chart(fig, use_container_width=True, key=f"pitch_{pair}_{theme_name}_{zoom_choice}_{show_rr_box}_{show_fvgs}_{show_sweeps}")

# =========================================================
# 14. Expectancy Audit, Session Breakdown, Monte Carlo & Portal Play Cards
# =========================================================
st.write("---")
st.markdown(f"### 📊 MATCH EXPECTANCY AUDIT: `{selected_label}` [{timeframe.upper()} · {exec_tag}]")

perf_df = calculate_historical_performance(
    df, selected_label, timeframe, is_usd_unit, pip_scale, p_dec, metric_label,
    target_rr, trade_management, stop_model, loss_cooldown_bars, spread_r_penalty,
    tp1_r=manip_tp1_r, use_limit_mode=use_limit_exec
)

if not perf_df.empty:
    completed = perf_df[perf_df['Result'].isin(['WIN', 'LOSS', 'SCRATCH'])].copy()
    wins = len(completed[completed['Result'] == 'WIN'])
    scratches = len(completed[completed['Result'] == 'SCRATCH'])
    losses = len(completed[completed['Result'] == 'LOSS'])
    total_decided = wins + losses

    win_rate = (wins / total_decided * 100) if total_decided > 0 else 0.0
    net_r = float(completed['r_numeric'].sum())
    gross_win = float(completed.loc[completed['r_numeric'] > 0, 'r_numeric'].sum())
    gross_loss = abs(float(completed.loc[completed['r_numeric'] < 0, 'r_numeric'].sum()))
    profit_factor = (gross_win / gross_loss) if gross_loss > 0 else (9.99 if gross_win > 0 else 0.0)
    equity_series = pd.concat([pd.Series([0.0]), completed['r_numeric'].cumsum().reset_index(drop=True)], ignore_index=True)
    max_dd = float((equity_series - equity_series.cummax()).min())

    sel_manip = compute_manipulated_metrics(completed, manip_count_tp1, manip_prune_pct)

    b1, b2, b3, b4 = st.columns(4)
    if "Manipulated" in wr_display_mode:
        b1.metric("🎭 Inflated Win Rate", f"{sel_manip['wr']:.1f}%", f"+{sel_manip['wr'] - win_rate:.1f}% vs Real ({win_rate:.1f}%)")
        b2.metric("🎭 Claimed Record", f"{sel_manip['wins']}W - {sel_manip['losses']}L", f"{sel_manip['tp1_wins']} TP1 Saves | -{sel_manip['pruned']}L Pruned")
        b3.metric("🎭 Claimed Pips/Pts", f"{sel_manip['pips']:+.1f}", f"Real Net R: {net_r:+.2f} R")
        b4.metric("Real Profit Factor", f"{profit_factor:.2f}", f"Max DD: {max_dd:.2f} R")
    else:
        b1.metric("Disciplined Plays", f"{len(perf_df)} Total", f"Spread -{spread_r_penalty:.2f}R/trade")
        b2.metric("Real Win Rate", f"{win_rate:.1f}%", f"🎭 Inflated: {sel_manip['wr']:.1f}% ({wins}W-{losses}L)")
        b3.metric("Net Expectancy", f"{net_r:+.2f} R", delta=f"PF {profit_factor:.2f}" if net_r > 0 else f"-PF {profit_factor:.2f}")
        b4.metric("Max Drawdown", f"{max_dd:.2f} R", f"Target 1:{target_rr:.1f} | {'NO BE' if 'No Breakeven' in trade_management else '+1R BE'}")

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
            title=dict(text="REAL HISTORICAL R-EQUITY CURVE (NET OF SPREAD)", font=dict(family="Orbitron, sans-serif", size=10, color=T['primary'])),
            xaxis_title="Closed Plays", yaxis_title="Net R",
            font=dict(family="JetBrains Mono, monospace", size=10, color="#94a3b8")
        )
        eq_fig.update_xaxes(showgrid=True, gridcolor=f"rgba({T['primary_rgb']}, 0.05)")
        eq_fig.update_yaxes(showgrid=True, gridcolor=f"rgba({T['primary_rgb']}, 0.05)")
        st.plotly_chart(eq_fig, use_container_width=True, key=f"eq_{pair}_{theme_name}")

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
            title=dict(text=f"MONTE CARLO CONE ({n_sims} SIMS // REAL WR {win_rate:.0f}%)", font=dict(family="Orbitron, sans-serif", size=10, color=T['primary'])),
            xaxis_title="Future Trades", yaxis_title="Account NAV ($)",
            font=dict(family="JetBrains Mono, monospace", size=10, color="#94a3b8"),
            legend=dict(orientation="h", yanchor="bottom", y=1.01, xanchor="right", x=1, bgcolor="rgba(0,0,0,0)", font=dict(size=9))
        )
        mc_fig.update_xaxes(showgrid=True, gridcolor=f"rgba({T['primary_rgb']}, 0.05)")
        mc_fig.update_yaxes(showgrid=True, gridcolor=f"rgba({T['primary_rgb']}, 0.05)")
        st.plotly_chart(mc_fig, use_container_width=True, key=f"mc_{pair}_{mc_horizon}_{theme_name}")

    sess_rows = []
    for s_name, grp in completed.groupby("Session"):
        sw = len(grp[grp['Result'] == 'WIN'])
        sb = len(grp[grp['Result'] == 'SCRATCH'])
        sl = len(grp[grp['Result'] == 'LOSS'])
        sdec = sw + sl
        swr = (sw / sdec * 100.0) if sdec > 0 else 0.0
        snet = float(grp['r_numeric'].sum())
        sgw = float(grp.loc[grp['r_numeric'] > 0, 'r_numeric'].sum())
        sgl = abs(float(grp.loc[grp['r_numeric'] < 0, 'r_numeric'].sum()))
        spf = (sgw / sgl) if sgl > 0 else (9.99 if sgw > 0 else 0.0)
        sess_rows.append({
            "Session Window": s_name, "Plays": len(grp),
            "Record (W-BE-L)": f"{sw}W - {sb}BE - {sl}L",
            "Win Rate": f"{swr:.1f}%", "Profit Factor": f"{spf:.2f}", "Net R": round(snet, 2)
        })

    sb_col1, sb_col2 = st.columns([1.15, 1.0])
    with sb_col1:
        with st.expander(f"🌍 SESSION EDGE BREAKDOWN // {selected_label.upper()}", expanded=True):
            if sess_rows:
                sess_df = pd.DataFrame(sess_rows).sort_values(by="Net R", ascending=False)
                sess_df["Net R"] = sess_df["Net R"].apply(lambda x: f"{x:+.2f} R")
                st.dataframe(sess_df, use_container_width=True, hide_index=True)

    with sb_col2:
        with st.expander(f"🗂️ DETAILED MATCH CALL LOG ({len(perf_df)} PLAYS)", expanded=False):
            st.dataframe(
                perf_df.drop(columns=['r_numeric', 'is_recent_half', 'pips_real', 'pips_tp1']).iloc[::-1],
                use_container_width=True, hide_index=True
            )
else:
    st.info(f"No setups triggered during active liquidity windows meeting {timeframe.upper()} + {htf_tf.upper()} alignment.")

# --- Portal-Style Live Play Cards Board (With Auto-Grade, TP1 Win & Trash-Can Delete) ---
j_list = st.session_state.signal_journal
j_wins = sum(1 for x in j_list if x["Status"] in ("WIN · TP1", "WIN · TP2"))
j_losses = sum(1 for x in j_list if x["Status"] == "LOSS")
j_open = sum(1 for x in j_list if x["Status"] == "OPEN")
j_wr = (j_wins / max(j_wins + j_losses, 1)) * 100.0 if (j_wins + j_losses) > 0 else 0.0
j_pips = sum(
    x["TP2Pips"] if x["Status"] == "WIN · TP2" else (x["TP1Pips"] if x["Status"] == "WIN · TP1" else (-x["RiskPips"] if x["Status"] == "LOSS" else 0.0))
    for x in j_list
)

with st.expander(f"🃏 WAR ROOM PLAY CARDS // {j_wr:.0f}% WIN ({j_wins}W - {j_losses}L | {j_open} OPEN | {j_pips:+.1f} PIPS)", expanded=bool(j_list)):
    if j_list:
        ctrl1, ctrl2, ctrl3 = st.columns([1.4, 1.4, 1.2])
        with ctrl1:
            if st.button("⚡ AUTO-GRADE OPEN PLAYS", use_container_width=True):
                graded_n = 0
                for item in st.session_state.signal_journal:
                    if item["Status"] != "OPEN":
                        continue
                    df_ref = market_data.get(item["Pitch"])
                    if df_ref is None or df_ref.empty:
                        continue
                    cur_h = float(df_ref['High'].iloc[-1])
                    cur_l = float(df_ref['Low'].iloc[-1])
                    if item["Side"] == "LONG":
                        if cur_h >= item["TP2"]:
                            item["Status"] = "WIN · TP2"; graded_n += 1
                        elif manip_count_tp1 and cur_h >= item["TP1"]:
                            item["Status"] = "WIN · TP1"; graded_n += 1
                        elif cur_l <= item["SL"]:
                            item["Status"] = "LOSS"; graded_n += 1
                    else:
                        if cur_l <= item["TP2"]:
                            item["Status"] = "WIN · TP2"; graded_n += 1
                        elif manip_count_tp1 and cur_l <= item["TP1"]:
                            item["Status"] = "WIN · TP1"; graded_n += 1
                        elif cur_h >= item["SL"]:
                            item["Status"] = "LOSS"; graded_n += 1
                st.toast(f"Auto-graded {graded_n} open card(s).")
                st.rerun()
        with ctrl2:
            j_df_export = pd.DataFrame(j_list)
            st.download_button(
                "⬇️ EXPORT CARDS CSV",
                data=j_df_export.to_csv(index=False).encode("utf-8"),
                file_name=f"war_room_plays_{now_est.strftime('%Y%m%d')}.csv",
                mime="text/csv", use_container_width=True
            )
        with ctrl3:
            if st.button("🗑️ CLEAR ALL CARDS", use_container_width=True):
                st.session_state.signal_journal = []
                st.rerun()

        card_cols = st.columns(2)
        for idx_rev, card in enumerate(reversed(j_list)):
            cid = card["id"]
            side_col = T['secondary'] if card["Side"] == "LONG" else T['danger']
            st_val = card["Status"]
            st_col = T['secondary'] if "WIN" in st_val else (T['danger'] if st_val == "LOSS" else "#94a3b8")
            with card_cols[idx_rev % 2]:
                st.markdown(f"""
<div class="play-card">
<div style="display:flex; justify-content:space-between; align-items:center;">
<div>
<b style="font-family:'Orbitron',sans-serif; font-size:0.86rem; color:#f8fafc;">{html.escape(card['Pitch'])}</b>
<span class="play-badge" style="background:rgba(255,255,255,0.06); color:{side_col}; border:1px solid {side_col};">{card['Side']}</span>
<span class="play-badge" style="background:rgba(255,255,255,0.06); color:{st_col}; border:1px solid {st_col};">{st_val}</span>
</div>
<span style="font-family:'JetBrains Mono',monospace; font-size:0.68rem; color:#64748b;">{card['Logged (EST)']}</span>
</div>
<div style="font-family:'JetBrains Mono',monospace; font-size:0.72rem; color:#94a3b8; margin-top:6px;">
Entry <b>{card['Entry']}</b> · SL <span style="color:{T['danger']};">{card['SL']}</span> · TP1 <span style="color:{T['warn']};">{card['TP1']}</span> · TP2 <span style="color:{T['secondary']};">{card['TP2']}</span><br>
{card['TF']} ({card['Order']}) · {card['Confirmed']} confirmed · {card['State']}
</div>
</div>
""", unsafe_allow_html=True)
                bc1, bc2, bc3, bc4 = st.columns(4)
                if bc1.button("TP1", key=f"tp1_{cid}", use_container_width=True):
                    card["Status"] = "WIN · TP1"; st.rerun()
                if bc2.button("TP2", key=f"tp2_{cid}", use_container_width=True):
                    card["Status"] = "WIN · TP2"; st.rerun()
                if bc3.button("LOSS", key=f"los_{cid}", use_container_width=True):
                    card["Status"] = "LOSS"; st.rerun()
                if bc4.button("🗑️", key=f"del_{cid}", use_container_width=True, help="Delete play from record (recalculates headline Win Rate)"):
                    st.session_state.signal_journal = [x for x in st.session_state.signal_journal if x["id"] != cid]
                    st.rerun()
    else:
        st.caption("Click **📝 LOG PLAY CARD** (or **🔀 LOG HEDGED**) in the Directive Panel above to build your live Play Cards board.")

# =========================================================
# 15. Thread-Safe 24/7 Telegram Sentinel Daemon (News Shield + Auto-Bench Synced)
# =========================================================
@st.cache_resource
def get_sentinel_state():
    return {
        "benched": set(),
        "auto_bench": True,
        "news_shield": True,
        "rr_target": 1.5,
        "tp1_r": 0.50,
        "use_limit": False,
        "started": False
    }

sentinel_state = get_sentinel_state()
sentinel_state["benched"] = set(benched_pitches)
sentinel_state["auto_bench"] = bool(auto_bench_losers)
sentinel_state["news_shield"] = bool(enforce_news_shield)
sentinel_state["rr_target"] = float(target_rr)
sentinel_state["tp1_r"] = float(manip_tp1_r)
sentinel_state["use_limit"] = bool(use_limit_exec)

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
            tp1_live = float(shared_state.get("tp1_r", 0.50))
            use_bench = bool(shared_state.get("auto_bench", True))
            use_news_shield = bool(shared_state.get("news_shield", True))
            use_lim = bool(shared_state.get("use_limit", False))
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
                df_t = process_mtf_indicators(df_ltf, df_htf, True, 20, 0.45)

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
                    dist_u = stop_d / scale_t
                    mode_lbl = "LIMIT 20 EMA" if use_lim else "MARKET CLOSE"

                    if is_buy:
                        sl_p = entry_p - stop_d
                        tp1_p = entry_p + (stop_d * tp1_live)
                        tp_p = entry_p + (stop_d * rr_live)
                        hdr = f"🟢 <b>TARGET LOCK // {mode_lbl} BUY</b>"
                    else:
                        sl_p = entry_p + stop_d
                        tp1_p = entry_p - (stop_d * tp1_live)
                        tp_p = entry_p - (stop_d * rr_live)
                        hdr = f"🔴 <b>TARGET LOCK // {mode_lbl} SELL</b>"

                    msg = (
                        f"{hdr}\n\n"
                        f"🏟️ <b>Pitch:</b> <code>{lbl}</code> [15m + 1H]\n"
                        f"⏱️ <b>Session:</b> {sess_name}\n"
                        f"🎯 <b>Entry:</b> <code>{entry_p:.{p_dec_t}f}</code>\n"
                        f"🛑 <b>Stop Loss:</b> <code>{sl_p:.{p_dec_t}f}</code> (-{dist_u:.1f} {m_lbl})\n"
                        f"⚡ <b>TP1 Scalp:</b> <code>{tp1_p:.{p_dec_t}f}</code> (+{dist_u * tp1_live:.1f} {m_lbl} | 1:{tp1_live:.2f})\n"
                        f"🏁 <b>TP2 Target:</b> <code>{tp_p:.{p_dec_t}f}</code> (+{dist_u * rr_live:.1f} {m_lbl} | 1:{rr_live:.1f})\n"
                        f"📊 <b>ADX:</b> {closed_bar['ADX']:.1f} (+DI {closed_bar['Plus_DI']:.0f} / -DI {closed_bar['Minus_DI']:.0f}) | <b>RSI:</b> {closed_bar['RSI']:.1f}\n"
                        f"🛡️ <b>Shields:</b> News Clear | Auto-Bench Verified"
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