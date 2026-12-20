import base64
from datetime import datetime, timedelta
import html
import json
import os
from pathlib import Path
import re
import time

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import pytz
import requests
import streamlit as st
import streamlit.components.v1 as components
from streamlit_autorefresh import st_autorefresh

from engine_v45 import (
    CURRENCY_LEGS,
    WATCHLIST,
    build_v45_features,
    config_from_dict,
    fetch_ohlc,
    get_asset_specs,
    get_ltf_squad_state,
    resolve_auto_profile,
    simulate_v45,
)

try:
    from google import genai
    GENAI_AVAILABLE = True
except Exception:
    GENAI_AVAILABLE = False

# =========================================================
# 1. Page Config, Auto-Refresh & Themes
# =========================================================
st.set_page_config(page_title="WAR ROOM v6.4 // PITCH COMMAND", page_icon="⚡", layout="wide", initial_sidebar_state="expanded")
refresh_cycle = st_autorefresh(interval=60_000, limit=2000, key="war_room_v64_sync")

HUD_THEMES = {
    "Cyber Cyan": {
        "primary": "#00f0ff", "primary_rgb": "0, 240, 255",
        "secondary": "#00ff9d", "secondary_rgb": "0, 255, 157",
        "danger": "#ff2a5f", "danger_rgb": "255, 42, 95",
        "warn": "#facc15", "bg": "#030712", "panel": "rgba(8, 15, 32, 0.88)",
        "label": "#7dd3fc", "up": "#00ff9d", "down": "#ff2a5f",
    },
    "Executive Gold": {
        "primary": "#f5c542", "primary_rgb": "245, 197, 66",
        "secondary": "#34d399", "secondary_rgb": "52, 211, 153",
        "danger": "#fb7185", "danger_rgb": "251, 113, 133",
        "warn": "#f59e0b", "bg": "#070603", "panel": "rgba(20, 16, 8, 0.90)",
        "label": "#fde68a", "up": "#f5c542", "down": "#fb7185",
    },
    "Crimson Ops": {
        "primary": "#ff2a5f", "primary_rgb": "255, 42, 95",
        "secondary": "#00ff9d", "secondary_rgb": "0, 255, 157",
        "danger": "#ff2a5f", "danger_rgb": "255, 42, 95",
        "warn": "#ff9e00", "bg": "#090306", "panel": "rgba(24, 8, 14, 0.90)",
        "label": "#fda4af", "up": "#00ff9d", "down": "#ff2a5f",
    },
}

def get_secret_safe(key_name: str, fallback: str = "") -> str:
    try:
        val = st.secrets.get(key_name)
        if val:
            return str(val).strip()
    except Exception:
        pass
    return os.getenv(key_name, fallback).strip()

if "operator_name" not in st.session_state:
    st.session_state.operator_name = str(st.query_params.get("operator", "Alex") or "Alex")
if "signal_journal" not in st.session_state:
    st.session_state.signal_journal = []

# =========================================================
# 2. Sidebar Command Deck
# =========================================================
presets_path = Path("tuned_presets.json")
tuned_presets = json.loads(presets_path.read_text(encoding="utf-8")) if presets_path.exists() else {}

st.sidebar.markdown("## ⚡ COMMAND DECK v6.4")
st.sidebar.caption(f"SYNC #{refresh_cycle} // PITCH COMMAND v4.5 ENGINE")

operator_name = st.sidebar.text_input("Operator Callsign", value=st.session_state.operator_name, max_chars=24).strip() or "COMMANDER"
st.session_state.operator_name = operator_name
safe_op = html.escape(operator_name.upper())

theme_name = st.sidebar.selectbox("HUD Color-Way", list(HUD_THEMES.keys()), index=0)
T = HUD_THEMES[theme_name]
voice_dialect = st.sidebar.selectbox("Voice & AI Dialect", ["🇯🇲 Jamaican Patois", "🇺🇸 Plain English"], index=0)
is_patois = "Jamaican" in voice_dialect

st.sidebar.write("---")
profile_source = st.sidebar.radio("v4.5 Profile Source", ["Validated 70:30 JSON", "Auto v4.5 Defaults"], index=0 if tuned_presets else 1)
wf_view = st.sidebar.selectbox("Walk-Forward Audit Window", ["30% Blind Test", "70% Train", "Full 730d"], index=0)
auto_bench_losers = st.sidebar.checkbox("🛡️ Auto-Bench Failed Blind Pitches", value=True, help="Benches any pair failing the 30% blind test (Net R ≤ 0, PF < 1.15, or < 10 trades).")
enforce_news_shield = st.sidebar.checkbox("🚨 Red-Folder News Shield (±45m)", value=True)
show_goal_lines = st.sidebar.checkbox("🥅 Plot Goal Lines (PDH/PDL/1H/2H)", value=True)

st.sidebar.write("---")
st.sidebar.markdown("### 🛡️ OANDA RISK SIZING")
account_nav = st.sidebar.number_input("Account NAV ($)", min_value=10.0, value=200.0, step=25.0)
risk_pct = st.sidebar.slider("Risk per Trade (%)", 0.25, 3.0, 1.0, 0.25) / 100.0
max_margin_pct = st.sidebar.slider("Max Margin Cap (%)", 10, 50, 30, 5) / 100.0
compounding_mode = st.sidebar.radio("Equity Sizing Mode", ["Compounded (% Equity)", "Fixed Risk ($)"], index=0)
use_compounding = compounding_mode.startswith("Compounded")
st.sidebar.caption(f"INITIAL 1R: ${account_nav * risk_pct:,.2f} | DAILY CAP (3R): -${account_nav * risk_pct * 3:,.2f}")

tg_token = get_secret_safe("TELEGRAM_BOT_TOKEN")
tg_chat_id = get_secret_safe("TELEGRAM_CHAT_ID")
gemini_api_key = get_secret_safe("GEMINI_API_KEY")
el_api_key = get_secret_safe("ELEVENLABS_API_KEY")
active_voice_id = (
    (get_secret_safe("ELEVENLABS_VOICE_ID_JM") or get_secret_safe("ELEVENLABS_VOICE_ID"))
    if is_patois else get_secret_safe("ELEVENLABS_VOICE_ID_EN")
)

st.sidebar.write("---")
st.sidebar.caption(f"AI MANAGER: {'🟢 GEMINI LINKED' if (gemini_api_key and GENAI_AVAILABLE) else '⚪ STANDBY'}")
st.sidebar.caption(f"TELEGRAM: {'🟢 MANUAL PUSH READY' if (tg_token and tg_chat_id) else '⚪ OFF (BROWSER MODE)'}")

# =========================================================
# 3. Cyber-HUD CSS
# =========================================================
st.markdown(f"""
<style>
@import url('https://fonts.googleapis.com/css2?family=JetBrains+Mono:wght@400;600;700&family=Orbitron:wght@500;700;900&family=Rajdhani:wght@500;600;700&display=swap');
.stApp {{
    background-color: {T['bg']};
    background-image:
        radial-gradient(circle at 16% 10%, rgba({T['primary_rgb']}, 0.09) 0%, transparent 40%),
        linear-gradient(rgba({T['primary_rgb']}, 0.03) 1px, transparent 1px),
        linear-gradient(90deg, rgba({T['primary_rgb']}, 0.03) 1px, transparent 1px);
    background-size: 100% 100%, 34px 34px, 34px 34px;
    color: #e2e8f0; font-family: 'Rajdhani', sans-serif;
}}
#MainMenu, footer {{visibility: hidden;}}
h1, h2, h3 {{ font-family: 'Orbitron', sans-serif !important; letter-spacing: 0.06em; }}
div[data-testid="stMetric"] {{
    background: {T['panel']}; border: 1px solid rgba({T['primary_rgb']}, 0.24);
    border-left: 3px solid {T['primary']}; border-radius: 4px 12px 4px 12px; padding: 14px 16px;
}}
div[data-testid="stMetricLabel"] p {{ font-family: 'Orbitron', sans-serif !important; font-size: 0.66rem !important; color: {T['label']} !important; }}
div[data-testid="stMetricValue"] div {{ font-family: 'JetBrains Mono', monospace !important; font-size: 1.32rem !important; color: #f8fafc !important; }}
.hud-header {{
    background: linear-gradient(90deg, rgba({T['primary_rgb']}, 0.12), {T['panel']} 60%, rgba({T['secondary_rgb']}, 0.08));
    border: 1px solid rgba({T['primary_rgb']}, 0.34); border-left: 4px solid {T['primary']};
    border-radius: 4px 14px 4px 14px; padding: 14px 20px; margin-bottom: 12px;
    display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 10px;
}}
.hud-title {{ font-family: 'Orbitron', sans-serif; font-size: 1.38rem; font-weight: 900; color: #f8fafc; }}
.hud-sub {{ font-family: 'JetBrains Mono', monospace; font-size: 0.74rem; color: #94a3b8; margin-top: 4px; }}
.hud-chip {{ font-family: 'JetBrains Mono', monospace; font-size: 0.72rem; font-weight: 700; padding: 5px 11px; border-radius: 20px; }}
.clock-grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap: 8px; margin-bottom: 12px; }}
.clock-pod {{ background: {T['panel']}; border: 1px solid rgba({T['primary_rgb']}, 0.20); border-radius: 6px; padding: 8px 12px; display: flex; justify-content: space-between; align-items: center; }}
.squad-grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(130px, 1fr)); gap: 8px; margin: 10px 0; }}
.squad-tile {{ background: rgba(4, 10, 22, 0.86); border: 1px solid rgba({T['primary_rgb']}, 0.22); border-radius: 6px; padding: 8px 12px; }}
.squad-lbl {{ font-family: 'Orbitron', sans-serif; font-size: 0.58rem; color: #94a3b8; letter-spacing: 0.1em; }}
.squad-val {{ font-family: 'JetBrains Mono', monospace; font-size: 0.86rem; font-weight: 700; margin-top: 3px; }}
.directive-box {{ border-radius: 4px 14px 4px 14px; padding: 14px 18px; margin: 8px 0 12px 0; }}
.directive-grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(115px, 1fr)); gap: 8px; margin-top: 10px; }}
.directive-cell {{ background: rgba(3, 7, 18, 0.74); border: 1px solid rgba(255,255,255,0.08); border-radius: 6px; padding: 8px 10px; }}
.directive-label {{ font-family: 'Orbitron', sans-serif; font-size: 0.58rem; color: #94a3b8; }}
.directive-val {{ font-family: 'JetBrains Mono', monospace; font-size: 0.94rem; font-weight: 700; color: #f8fafc; margin-top: 2px; }}
.ai-box {{ background: linear-gradient(135deg, rgba({T['primary_rgb']}, 0.10), rgba(5, 11, 24, 0.94)); border: 1px solid rgba({T['primary_rgb']}, 0.40); border-left: 4px solid {T['primary']}; border-radius: 6px 12px; padding: 14px 18px; margin: 10px 0; }}
@keyframes tickerScroll {{ 0% {{ transform: translateX(0%); }} 100% {{ transform: translateX(-50%); }} }}
.ticker-wrap {{ width: 100%; overflow: hidden; background: rgba(2, 6, 16, 0.92); border: 1px solid rgba({T['primary_rgb']}, 0.24); border-radius: 6px; padding: 7px 0; margin-bottom: 12px; }}
.ticker-track {{ display: inline-flex; white-space: nowrap; animation: tickerScroll 36s linear infinite; }}
.ticker-item {{ font-family: 'JetBrains Mono', monospace; font-size: 0.78rem; padding: 0 20px; border-right: 1px solid rgba({T['primary_rgb']}, 0.16); }}
</style>
""", unsafe_allow_html=True)

# =========================================================
# 4. Clocks, News Shield & Cached Data Loaders
# =========================================================
est_tz = pytz.timezone("US/Eastern")
now_est = datetime.now(est_tz)
now_utc = datetime.now(pytz.UTC)

@st.cache_data(ttl=1800, show_spinner=False)
def fetch_red_folder_news():
    url = "https://nfs.faireconomy.media/ff_calendar_thisweek.json"
    tracked = {"USD", "EUR", "GBP", "JPY", "CAD", "AUD"}
    try:
        r = requests.get(url, headers={"User-Agent": "Mozilla/5.0"}, timeout=8)
        if r.status_code != 200:
            return [], f"HTTP {r.status_code}"
        parsed = []
        for ev in r.json():
            if str(ev.get("impact", "")).lower() != "high":
                continue
            ccy = str(ev.get("country", "")).upper()
            if ccy not in tracked:
                continue
            try:
                dt_u = pd.to_datetime(ev.get("date", ""), utc=True).to_pydatetime()
                parsed.append({
                    "title": str(ev.get("title", "High Impact")),
                    "country": ccy,
                    "dt_utc": dt_u,
                    "time_est": dt_u.astimezone(est_tz).strftime("%a %I:%M %p EST"),
                    "forecast": str(ev.get("forecast", "") or "—"),
                    "previous": str(ev.get("previous", "") or "—"),
                })
            except Exception:
                continue
        parsed.sort(key=lambda x: x["dt_utc"])
        return parsed, "ONLINE"
    except Exception:
        return [], "OFFLINE"

def evaluate_news_shield(symbol, events, ref_utc):
    b_c, q_c = CURRENCY_LEGS.get(symbol, (None, None))
    rel = {c for c in (b_c, q_c) if c and c not in ("XAU", "BTC")}
    if symbol in ("GC=F", "BTC-USD"):
        rel.add("USD")
    for ev in events:
        if ev["country"] not in rel:
            continue
        mins = (ev["dt_utc"] - ref_utc).total_seconds() / 60.0
        if -30 <= mins <= 45:
            return True, ev, mins
    return False, None, None

@st.cache_data(ttl=300, show_spinner=False)
def load_1h_features(symbol: str):
    raw = fetch_ohlc(symbol, interval="1h", period="730d", min_bars=250)
    return build_v45_features(raw) if raw is not None else None

@st.cache_data(ttl=60, show_spinner=False)
def load_live_ltf_squads(symbol: str):
    return get_ltf_squad_state(symbol, "5m", "5d"), get_ltf_squad_state(symbol, "15m", "10d")

@st.cache_data(ttl=1800, show_spinner=False)
def synthesize_elevenlabs_b64(text_payload: str, api_key: str, voice_id: str) -> str:
    if not (api_key and voice_id):
        return ""
    try:
        r = requests.post(
            f"https://api.elevenlabs.io/v1/text-to-speech/{voice_id}",
            headers={"xi-api-key": api_key, "Content-Type": "application/json", "Accept": "audio/mpeg"},
            json={"text": text_payload, "model_id": "eleven_multilingual_v2", "voice_settings": {"stability": 0.45, "similarity_boost": 0.80}},
            timeout=15,
        )
        if r.status_code == 200 and r.content:
            return base64.b64encode(r.content).decode("utf-8")
    except Exception:
        pass
    return ""

def is_fx_weekend(dt_est):
    wd, hr = dt_est.weekday(), dt_est.hour + dt_est.minute / 60.0
    return (wd == 4 and hr >= 17.0) or wd == 5 or (wd == 6 and hr < 17.0)

def get_killzone_countdown(dt_est):
    if is_fx_weekend(dt_est):
        return "FX WEEKEND // OPENS SUN 17:00 EST"
    hr = dt_est.hour + dt_est.minute / 60.0
    if 3.0 <= hr < 11.5:
        return "🟢 1ST HALF (LONDON) LIVE" + (" + 2ND HALF OVERLAP" if hr >= 8.0 else "")
    if 11.5 <= hr < 16.5:
        return "🟢 2ND HALF (NEW YORK) LIVE"
    t = dt_est.replace(hour=3, minute=0, second=0, microsecond=0)
    if t <= dt_est:
        t += timedelta(days=1)
    h, m = divmod(int((t - dt_est).total_seconds() // 60), 60)
    return f"NEXT 1ST HALF (LONDON): {h:02d}H {m:02d}M"

red_news_events, news_status = fetch_red_folder_news()

# =========================================================
# 5. Scan All 9 Pitches (70:30 Walk-Forward + Live Signals)
# =========================================================
loaded = {}
league_rows = []
ticker_items = []
active_locks = []
benched_set = set()
power_buckets = {}

for label, sym in WATCHLIST.items():
    feat = load_1h_features(sym)
    if feat is None or len(feat) < 100:
        continue
    split = int(len(feat) * 0.70)
    is_jpy, is_crypto, is_gold, is_usd_unit, p_dec, pip_scale, metric_label = get_asset_specs(sym)

    if profile_source == "Validated 70:30 JSON" and label in tuned_presets:
        cfg = config_from_dict(tuned_presets[label])
    else:
        cfg = resolve_auto_profile(sym)

    train_res = simulate_v45(feat.iloc[:split], cfg, p_dec)
    blind_res = simulate_v45(feat.iloc[split:], cfg, p_dec)
    full_res = simulate_v45(feat, cfg, p_dec)
    win_res = blind_res if wf_view == "30% Blind Test" else (train_res if wf_view == "70% Train" else full_res)

    passed_wf = bool(blind_res["net_r"] > 0 and blind_res["pf"] >= 1.15 and blind_res["trades"] >= 10)
    is_benched = bool(auto_bench_losers and not passed_wf)
    if is_benched:
        benched_set.add(label)

    live_bar = feat.iloc[-1]
    closed_bar = feat.iloc[-2]
    news_blk, ev_obj, ev_mins = evaluate_news_shield(sym, red_news_events, now_utc)
    shield_trip = enforce_news_shield and news_blk

    # Ticker tape
    ref_c = float(feat["Close"].iloc[max(0, len(feat) - 25)])
    pct_chg = ((float(live_bar["Close"]) - ref_c) / max(ref_c, 1e-9)) * 100.0
    col_c = T["secondary"] if pct_chg >= 0 else T["danger"]
    ticker_items.append(f'<span class="ticker-item"><b>{label.split()[0]}</b> {live_bar["Close"]:.{p_dec}f} <span style="color:{col_c};">{"▲" if pct_chg >= 0 else "▼"} {pct_chg:+.2f}%</span></span>')

    # Currency power proxy
    atr_s = max(float(closed_bar["atr"]), 1e-9)
    z_val = float(np.clip(((float(live_bar["Close"]) - float(closed_bar["ema20"])) / atr_s) * 14.0, -30, 30))
    b_c, q_c = CURRENCY_LEGS.get(sym, (None, None))
    if b_c:
        power_buckets.setdefault(b_c, []).append(z_val)
    if q_c and b_c not in ("XAU", "BTC"):
        power_buckets.setdefault(q_c, []).append(-z_val)

    # Closed-bar v4.5 trigger evaluation
    b_trig = bool(closed_bar["bull_sweep"]) if cfg.entry_mode == "sweeps_only" else bool(closed_bar["bull_sweep"] or closed_bar["bull_tempo"])
    s_trig = bool(closed_bar["bear_sweep"]) if cfg.entry_mode == "sweeps_only" else bool(closed_bar["bear_sweep"] or closed_bar["bear_tempo"])
    sess_ok = bool(closed_bar["in_sess"])
    pace_ok = not bool(closed_bar["walking"])

    go_long = (closed_bar["stance"] == 1) and b_trig and sess_ok and pace_ok
    go_short = (closed_bar["stance"] == -1) and s_trig and sess_ok and pace_ok

    if is_benched:
        sig_txt = "🪑 BENCHED"
    elif shield_trip and (go_long or go_short):
        sig_txt = "🚨 NEWS LOCK"
    elif go_long:
        sig_txt = "🟢 ATTACK BUY"
        active_locks.append(f"{label} BUY")
    elif go_short:
        sig_txt = "🔴 DEFEND SELL"
        active_locks.append(f"{label} SELL")
    else:
        sig_txt = "STANDBY"

    stance_txt = "▲ ATTACKING" if closed_bar["stance"] == 1 else ("▼ DEFENDING" if closed_bar["stance"] == -1 else "◆ CHOP")

    loaded[label] = {
        "feat": feat, "split": split, "cfg": cfg,
        "train": train_res, "blind": blind_res, "full": full_res, "win": win_res,
        "passed": passed_wf, "benched": is_benched,
        "go_long": go_long, "go_short": go_short, "news_blk": news_blk, "ev_obj": ev_obj, "ev_mins": ev_mins,
    }
    league_rows.append({
        "Pitch": label,
        "Roster": "🟢 STARTING XI" if not is_benched else "🪑 BENCHED",
        "1H Stance": stance_txt,
        "Closed Signal": sig_txt,
        "70% Train R": f"{train_res['net_r']:+.1f}R ({train_res['trades']})",
        "30% Blind R": round(blind_res["net_r"], 2),
        "Blind Trades": blind_res["trades"],
        "Blind PF": blind_res["pf"],
        "Blind WR%": blind_res["wr"],
        "Blind DD": f"{blind_res['max_dd']:.1f}R",
        "Preset": f"{cfg.entry_mode} · {cfg.sl_mode}@{cfg.sl_mult} · {cfg.tp2_rr}R",
    })

if not loaded:
    st.error("No 1H data returned from yfinance. Check internet connectivity and refresh.")
    st.stop()

# =========================================================
# 6. Top Ticker, Header, Clocks & League Table
# =========================================================
st.markdown(f'<div class="ticker-wrap"><div class="ticker-track">{"".join(ticker_items)}{"".join(ticker_items)}</div></div>', unsafe_allow_html=True)

active_xi = len(loaded) - len(benched_set)
st.markdown(f"""
<div class="hud-header">
  <div>
    <div class="hud-title">⚡ WAR ROOM v6.4 // PITCH COMMAND ENGINE</div>
    <div class="hud-sub">CLOCK: {now_est.strftime('%H:%M:%S EST')} &nbsp;|&nbsp; ENGINE: 1H v4.5 (730D WALK-FORWARD) &nbsp;|&nbsp; STARTING XI: {active_xi}/{len(loaded)} &nbsp;|&nbsp; {get_killzone_countdown(now_est)}</div>
  </div>
  <div style="display:flex; gap:8px; flex-wrap:wrap;">
    <span class="hud-chip" style="background:rgba({T['secondary_rgb']},0.14); color:{T['secondary']}; border:1px solid {T['secondary']};">OPERATOR: {safe_op}</span>
    <span class="hud-chip" style="background:rgba({T['primary_rgb']},0.14); color:{T['primary']}; border:1px solid {T['primary']};">NEWS: {news_status}</span>
  </div>
</div>
""", unsafe_allow_html=True)

fx_wknd = is_fx_weekend(now_est)
clocks = [("SYDNEY", "Australia/Sydney", 8, 17), ("TOKYO", "Asia/Tokyo", 9, 18), ("LONDON (1H)", "Europe/London", 8, 17), ("NEW YORK (2H)", "America/New_York", 8, 17)]
pods = []
for city, tzn, oh, ch in clocks:
    ldt = datetime.now(pytz.timezone(tzn))
    op = (not fx_wknd) and (oh <= ldt.hour < ch)
    pods.append(f'<div class="clock-pod"><div><div style="font-family:Orbitron;font-size:0.68rem;color:{T["label"]};">{city}</div><div style="font-family:JetBrains Mono;font-size:1rem;font-weight:700;">{ldt.strftime("%H:%M")}</div></div><span style="font-family:JetBrains Mono;font-size:0.72rem;font-weight:700;color:{T["secondary"] if op else "#64748b"};">{"OPEN" if op else ("WKND" if fx_wknd else "CLOSED")}</span></div>')
st.markdown(f'<div class="clock-grid">{"".join(pods)}</div>', unsafe_allow_html=True)

if active_locks:
    st.success(f"⚡ **CONFIRMED 1H PITCH LOCK:** {', '.join(active_locks)}")
else:
    st.info(f"🛰️ **RADAR CLEAN:** Monitoring {active_xi} validated Starting XI pitch(es) on closed 1H candles during 1st/2nd Half sessions.")

c_lg, c_news = st.columns([1.65, 0.85])
with c_lg:
    with st.expander("🏆 70:30 WALK-FORWARD LEAGUE TABLE (1H · 730D)", expanded=True):
        lg_df = pd.DataFrame(league_rows).sort_values(by=["Roster", "Blind PF"], ascending=[True, False])
        st.dataframe(lg_df, width="stretch", hide_index=True)
with c_news:
    with st.expander(f"🚨 RED-FOLDER NEWS SHIELD ({len(red_news_events)} EVENTS)", expanded=False):
        if red_news_events:
            st.dataframe(pd.DataFrame([{"CCY": e["country"], "EST": e["time_est"], "Event": e["title"]} for e in red_news_events[:10]]), width="stretch", hide_index=True)
        else:
            st.caption(f"Feed status: {news_status}")

st.write("---")

# =========================================================
# 7. Pitch Focus: 4-Squad HUD, Order Ticket & Voice Debrief
# =========================================================
pitch_opts = lg_df["Pitch"].tolist()
if "focus_pitch" not in st.session_state or st.session_state.focus_pitch not in pitch_opts:
    st.session_state.focus_pitch = pitch_opts[0]
selected_label = st.selectbox("🎯 SELECT PITCH FOCUS:", pitch_opts, key="focus_pitch")

P = loaded[selected_label]
feat, cfg = P["feat"], P["cfg"]
sym = WATCHLIST[selected_label]
is_jpy, is_crypto, is_gold, is_usd_unit, p_dec, pip_scale, metric_label = get_asset_specs(sym)

live_bar = feat.iloc[-1]
closed_bar = feat.iloc[-2]
sq_5m, sq_15m = load_live_ltf_squads(sym)
sq_1h, sq_4h = int(closed_bar["sq_1h"]), int(closed_bar["sq_4h"])

def sq_txt(val):
    if val is None:
        return "— N/A —", "#64748b"
    return ("▲ ATTACK", T["secondary"]) if val == 1 else (("▼ DEFEND", T["danger"]) if val == -1 else ("◆ MIDFIELD", T["primary"]))

s5_t, s5_c = sq_txt(sq_5m)
s15_t, s15_c = sq_txt(sq_15m)
s1h_t, s1h_c = sq_txt(sq_1h)
s4h_t, s4h_c = sq_txt(sq_4h)

stance_lbl = "ATTACKING" if closed_bar["stance"] == 1 else ("DEFENDING" if closed_bar["stance"] == -1 else "MIDFIELD CHOP")
stance_col = T["secondary"] if closed_bar["stance"] == 1 else (T["danger"] if closed_bar["stance"] == -1 else T["primary"])
tempo_lbl = "END-TO-END" if closed_bar["end_to_end"] else ("WALKING PACE" if closed_bar["walking"] else "MATCH FLOW")
pace_val = float(closed_bar["atr"]) / pip_scale
pace_str = f"${pace_val:.2f}" if is_usd_unit else f"{pace_val:.1f} pips"
poss_buy = int(closed_bar["possession_buy"])

st.markdown(f"""
<div class="squad-grid">
  <div class="squad-tile"><div class="squad-lbl">STANCE (1H+4H+200)</div><div class="squad-val" style="color:{stance_col};">{stance_lbl}</div></div>
  <div class="squad-tile"><div class="squad-lbl">5M SQUAD</div><div class="squad-val" style="color:{s5_c};">{s5_t}</div></div>
  <div class="squad-tile"><div class="squad-lbl">15M SQUAD</div><div class="squad-val" style="color:{s15_c};">{s15_t}</div></div>
  <div class="squad-tile"><div class="squad-lbl">1H / 4H SQUADS</div><div class="squad-val" style="color:{s1h_c};">{s1h_t.split()[0]} 1H &nbsp;/&nbsp; <span style="color:{s4h_c};">{s4h_t.split()[0]} 4H</span></div></div>
  <div class="squad-tile"><div class="squad-lbl">PACE &amp; TEMPO</div><div class="squad-val" style="color:#f8fafc;">{pace_str} · {tempo_lbl}</div></div>
  <div class="squad-tile"><div class="squad-lbl">POSSESSION (B/S)</div><div class="squad-val" style="color:{T['secondary'] if poss_buy >= 50 else T['danger']};">{poss_buy}% / {100 - poss_buy}%</div></div>
</div>
""", unsafe_allow_html=True)

# Live OANDA Bracket Calculation
is_long_dir = True if P["go_long"] else (False if P["go_short"] else (closed_bar["stance"] >= 0))
entry_px = float(closed_bar["Close"]) if (P["go_long"] or P["go_short"]) else float(live_bar["Close"])
atr_c = float(closed_bar["atr"])
if cfg.sl_mode == "fixed_atr":
    sl_dist = max(atr_c * cfg.sl_mult, atr_c * 0.5)
else:
    sl_dist = max(entry_px - (float(closed_bar["Low"]) - atr_c * cfg.sl_mult), atr_c * 0.5) if is_long_dir else max((float(closed_bar["High"]) + atr_c * cfg.sl_mult) - entry_px, atr_c * 0.5)

sl_px = (entry_px - sl_dist) if is_long_dir else (entry_px + sl_dist)
tp1_px = (entry_px + sl_dist * cfg.tp1_rr) if is_long_dir else (entry_px - sl_dist * cfg.tp1_rr)
tp2_px = (entry_px + sl_dist * cfg.tp2_rr) if is_long_dir else (entry_px - sl_dist * cfg.tp2_rr)
stop_units = sl_dist / pip_scale
dir_txt = "LONG" if is_long_dir else "SHORT"

risk_usd = account_nav * risk_pct
if is_usd_unit:
    m_rate = 0.50 if is_crypto else 0.05
    u_allowed = min(risk_usd / max(sl_dist, 1e-6), (account_nav * max_margin_pct) / max(entry_px * m_rate, 1e-6))
    req_margin = u_allowed * entry_px * m_rate
    size_lbl = f"{u_allowed:.4f} BTC" if is_crypto else f"{u_allowed:.2f} oz"
else:
    m_rate = 0.05 if is_jpy else 0.02
    pip_val_lot = (pip_scale / entry_px) * 100_000 if is_jpy else 10.0
    lots_allowed = min(risk_usd / max(stop_units * pip_val_lot, 1e-6), (account_nav * max_margin_pct) / (100_000.0 * m_rate))
    req_margin = lots_allowed * 100_000.0 * m_rate
    size_lbl = f"{lots_allowed * 100_000:,.0f} Units" if lots_allowed < 0.1 else f"{lots_allowed:.2f} Lots"

m1, m2, m3, m4 = st.columns(4)
m1.metric("Live / Closed Price", f"{live_bar['Close']:.{p_dec}f}", f"Away Box {closed_bar['pdh']:.{p_dec}f}")
m2.metric("Goal Floor (Home / 1H)", f"{closed_bar['pdl']:.{p_dec}f}", f"1st Half {closed_bar['first_half_low']:.{p_dec}f}" if pd.notna(closed_bar["first_half_low"]) else "—")
m3.metric(f"OANDA Size ({risk_pct*100:.1f}%)", size_lbl, f"SL {stop_units:.1f} {metric_label} | Margin ${req_margin:,.2f}")
m4.metric("30% Blind Test", f"{P['blind']['net_r']:+.2f} R", f"PF {P['blind']['pf']:.2f} | {P['blind']['trades']} trades")

# Directive Box
if enforce_news_shield and P["news_blk"] and P["ev_obj"]:
    box_col, box_hdr = T["danger"], f"🚨 NO TRADE // RED-FOLDER NEWS LOCK ({P['ev_obj']['country']} {int(P['ev_mins'])}m)"
elif P["benched"]:
    box_col, box_hdr = T["warn"], f"🪑 AUTO-BENCHED // FAILED 30% BLIND TEST (PF {P['blind']['pf']:.2f})"
elif P["go_long"] or P["go_short"]:
    box_col = T["secondary"] if P["go_long"] else T["danger"]
    box_hdr = f"{'🟢 CONFIRMED ATTACK LONG' if P['go_long'] else '🔴 CONFIRMED DEFEND SHORT'} // {selected_label} 1H"
else:
    box_col, box_hdr = T["primary"], f"🛰️ STANDBY // PROJECTED {dir_txt} BRACKET ({cfg.entry_mode.upper()})"

st.markdown(f"""
<div class="directive-box" style="background:{T['panel']}; border:1px solid {box_col}; border-left:5px solid {box_col};">
  <div style="font-family:Orbitron; font-size:0.92rem; font-weight:900; color:{box_col};">{box_hdr}</div>
  <div class="directive-grid">
    <div class="directive-cell"><div class="directive-label">Entry</div><div class="directive-val">{entry_px:.{p_dec}f}</div></div>
    <div class="directive-cell"><div class="directive-label">Stop Loss (-1R)</div><div class="directive-val" style="color:{T['danger']};">{sl_px:.{p_dec}f}</div></div>
    <div class="directive-cell"><div class="directive-label">TP1 ({cfg.tp1_rr}R)</div><div class="directive-val" style="color:{T['primary']};">{tp1_px:.{p_dec}f} {'(50%+BE)' if cfg.use_partial else '(OFF)'}</div></div>
    <div class="directive-cell"><div class="directive-label">Final TP ({cfg.tp2_rr}R)</div><div class="directive-val" style="color:{T['secondary']};">{tp2_px:.{p_dec}f}</div></div>
    <div class="directive-cell"><div class="directive-label">Strict Size</div><div class="directive-val">{size_lbl}</div></div>
  </div>
</div>
""", unsafe_allow_html=True)

b_col1, b_col2, b_col3 = st.columns([1.1, 1.1, 1.2])
with b_col1:
    if st.button(f"📝 LOG {dir_txt} PLAY CARD", width="stretch", key=f"log_{sym}"):
        st.session_state.signal_journal.append({
            "ID": f"PC-{len(st.session_state.signal_journal)+1:03d}",
            "Time (EST)": now_est.strftime("%Y-%m-%d %H:%M"),
            "Pitch": selected_label, "Side": dir_txt, "Status": "OPEN",
            "Entry": round(entry_px, p_dec), "SL": round(sl_px, p_dec),
            "TP": round(tp2_px, p_dec), "Size": size_lbl, "Target R": cfg.tp2_rr, "Net R": 0.0,
        })
        st.toast(f"Logged {selected_label} {dir_txt} play card.")
with b_col2:
    run_debrief = st.button(f"🧠 AI VOICE DEBRIEF", width="stretch", key=f"ai_{sym}")
with b_col3:
    if tg_token and tg_chat_id and st.button("📡 PUSH CARD TO TELEGRAM", width="stretch", key=f"tg_{sym}"):
        msg = (
            f"⚡ <b>PITCH COMMAND v6.4 // {selected_label} 1H ({dir_txt})</b>\n"
            f"Stance: <b>{stance_lbl}</b> | Roster: {'STARTING XI' if not P['benched'] else 'BENCHED'}\n"
            f"🎯 Entry: <code>{entry_px:.{p_dec}f}</code> | 🛑 SL: <code>{sl_px:.{p_dec}f}</code> | 🏆 TP ({cfg.tp2_rr}R): <code>{tp2_px:.{p_dec}f}</code>\n"
            f"📏 Size: <b>{size_lbl}</b> | 30% Blind PF: <b>{P['blind']['pf']:.2f}</b>"
        )
        try:
            r = requests.post(f"https://api.telegram.org/bot{tg_token}/sendMessage", json={"chat_id": tg_chat_id, "text": msg, "parse_mode": "HTML"}, timeout=10)
            st.toast("Sent to Telegram." if r.status_code == 200 else f"Telegram error {r.status_code}")
        except Exception as e:
            st.error(f"Telegram failed: {e}")

# AI Assistant Manager Voice Debrief
dk_txt, dk_aud = f"db_txt_{sym}", f"db_aud_{sym}"
if run_debrief:
    if not (GENAI_AVAILABLE and gemini_api_key):
        st.warning("Add `GEMINI_API_KEY` in Streamlit Secrets to enable AI debriefs.")
    else:
        with st.spinner("Generating tactical debrief..."):
            try:
                client = genai.Client(api_key=gemini_api_key)
                style = "Speak in sharp Jamaican Patois with football/soccer tactical metaphors." if is_patois else "Speak like a disciplined prop-desk risk manager using football/soccer metaphors."
                prompt = (
                    f"{style} Give Commander {operator_name} a 3-bullet read (max 90 words) for {selected_label} 1H:\n"
                    f"Stance: {stance_lbl} (5m:{s5_t}, 15m:{s15_t}, 1h:{s1h_t}, 4h:{s4h_t}) | Pace: {pace_str} ({tempo_lbl}) | Possession: {poss_buy}% Buy.\n"
                    f"Price {live_bar['Close']:.{p_dec}f} | Away Box {closed_bar['pdh']:.{p_dec}f} | Home Line {closed_bar['pdl']:.{p_dec}f}.\n"
                    f"70:30 Blind Test: {P['blind']['net_r']:+.1f}R across {P['blind']['trades']} trades, PF {P['blind']['pf']:.2f}, Benched={P['benched']}.\n"
                    f"Output 3 bullets: (1) Pitch Structure, (2) Goal Line & Edge Check, (3) Verdict (Strike / Wait / Bench)."
                )
                txt = ""
                last_err = None
                for mdl in ("gemini-3.5-flash-lite", "gemini-4-hydrogen", "gemini-3.8-flash", "gemini-3.1-flash-lite"):
                    for attempt in range(2):
                        try:
                            resp = client.models.generate_content(model=mdl, contents=prompt)
                            if resp and resp.text:
                                txt = resp.text.strip()
                                break
                        except Exception as me:
                            last_err = me
                            err_s = str(me)
                            if "503" in err_s or "UNAVAILABLE" in err_s or "429" in err_s:
                                time.sleep(1.0 + attempt)
                                continue
                            break
                    if txt:
                        break
                if not txt:
                    raise last_err if last_err else RuntimeError("Empty Gemini response")
                spoken = re.sub(r"[*#`>_•]", " ", txt)
                st.session_state[dk_txt] = txt
                st.session_state[dk_aud] = synthesize_elevenlabs_b64(spoken, el_api_key, active_voice_id)
            except Exception as e:
                st.error(f"Gemini error: {e}")

if dk_txt in st.session_state:
    body = st.session_state[dk_txt]
    aud_b64 = st.session_state.get(dk_aud, "")
    st.markdown(f'<div class="ai-box"><b>🧠 ASSISTANT MANAGER // {selected_label}</b><br>{html.escape(body).replace(chr(10), "<br>")}</div>', unsafe_allow_html=True)
    spoken_json = json.dumps(re.sub(r"[*#`>_•]", " ", body))
    components.html(f"""
    <button onclick="playDb()" style="padding:6px 14px;background:#0f172a;border:1px solid {T['primary']};color:#f8fafc;border-radius:6px;cursor:pointer;font-family:monospace;">🔊 PLAY BRIEFING</button>
    <script>
      const txt = {spoken_json}; const b64 = "{aud_b64}"; const patois = {"true" if is_patois else "false"};
      function playDb() {{
        if (b64) {{ new Audio("data:audio/mpeg;base64," + b64).play(); return; }}
        if (!('speechSynthesis' in window)) return;
        window.speechSynthesis.cancel();
        const u = new SpeechSynthesisUtterance(txt);
        const vs = window.speechSynthesis.getVoices();
        const pref = patois ? vs.find(v => /en[-_]JM|en[-_]GB/i.test(v.lang)) : vs.find(v => /en[-_]US/i.test(v.lang));
        if (pref) u.voice = pref;
        window.speechSynthesis.speak(u);
      }}
    </script>
    """, height=38)

# =========================================================
# 8. Pitch Chart (EMA Ribbon + Goal Lines + Sweeps) & 70:30 Audit
# =========================================================
view = feat.tail(140)
fig = go.Figure()
fig.add_trace(go.Candlestick(
    x=view.index, open=view["Open"], high=view["High"], low=view["Low"], close=view["Close"],
    increasing=dict(line=dict(color=T["up"]), fillcolor=T["up"]),
    decreasing=dict(line=dict(color=T["down"]), fillcolor=T["down"]), name="1H",
))
fig.add_trace(go.Scatter(x=view.index, y=view["ema20"], line=dict(color=T["primary"], width=1.8), name="20 EMA"))
fig.add_trace(go.Scatter(x=view.index, y=view["ema50"], line=dict(color="#38bdf8", width=1.2, dash="dash"), fill="tonexty", fillcolor=f"rgba({T['primary_rgb']}, 0.08)", name="50 EMA"))
fig.add_trace(go.Scatter(x=view.index, y=view["ema200"], line=dict(color="#94a3b8", width=1.6, dash="dot"), name="200 EMA"))

if show_goal_lines:
    fig.add_hline(y=float(closed_bar["pdh"]), line_color="#ffb800", line_dash="dot", annotation_text=f"Away Box {closed_bar['pdh']:.{p_dec}f}")
    fig.add_hline(y=float(closed_bar["pdl"]), line_color="#ffe600", line_dash="dot", annotation_text=f"Home Line {closed_bar['pdl']:.{p_dec}f}")
    if pd.notna(closed_bar["first_half_low"]):
        fig.add_hline(y=float(closed_bar["first_half_low"]), line_color="#00d2ff", line_dash="dash", annotation_text="1st Half Low")
    if pd.notna(closed_bar["second_half_low"]):
        fig.add_hline(y=float(closed_bar["second_half_low"]), line_color="#d946ef", line_dash="dash", annotation_text="2nd Half Low")

bs = view[view["bull_sweep"]]
ss = view[view["bear_sweep"]]
off = float(view["atr"].median()) * 0.45
fig.add_trace(go.Scatter(x=bs.index, y=bs["Low"] - off, mode="markers", marker=dict(symbol="triangle-up", size=10, color=T["secondary"]), name="Attack Sweep"))
fig.add_trace(go.Scatter(x=ss.index, y=ss["High"] + off, mode="markers", marker=dict(symbol="triangle-down", size=10, color=T["danger"]), name="Defend Sweep"))

fig.update_layout(
    template="plotly_dark", paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(6,12,26,0.9)",
    xaxis_rangeslider_visible=False, height=500, margin=dict(l=10, r=10, t=30, b=10),
    title=f"{selected_label} 1H // Pitch Command v4.5 Goal Lines & Sweeps",
)
if not is_crypto:
    fig.update_xaxes(rangebreaks=[dict(bounds=["sat", "mon"])])
st.plotly_chart(fig, width="stretch")

# Walk-Forward Equity Curve + Monte Carlo Cone
st.markdown(f"### 📊 WALK-FORWARD AUDIT: `{selected_label}` [{wf_view} · {compounding_mode}]")
res = P["win"]

bal = float(account_nav)
bal_curve = [bal]
risk_hist, pnl_hist, bal_hist = [], [], []
for r_val in res["r_list"]:
    t_risk = (bal * risk_pct) if use_compounding else risk_usd
    t_pnl = t_risk * float(r_val)
    bal = max(bal + t_pnl, 0.0) if use_compounding else (bal + t_pnl)
    risk_hist.append(round(t_risk, 2))
    pnl_hist.append(round(t_pnl, 2))
    bal_hist.append(round(bal, 2))
    bal_curve.append(round(bal, 2))

bal_arr = np.array(bal_curve, dtype=float)
peak_arr = np.maximum.accumulate(bal_arr)
max_dd_pct = float(((bal_arr - peak_arr) / np.maximum(peak_arr, 1e-9)).min() * 100.0)
net_usd = bal_curve[-1] - float(account_nav)
net_pct = (net_usd / max(float(account_nav), 1e-9)) * 100.0

a1, a2, a3, a4 = st.columns(4)
a1.metric("Trades", res["trades"], f"Preset: {cfg.sl_mode}@{cfg.sl_mult}")
a2.metric("Win Rate", f"{res['wr']:.1f}%", f"Target {cfg.tp2_rr}R")
a3.metric("Profit Factor", f"{res['pf']:.2f}", f"Max DD {max_dd_pct:.1f}% ({res['max_dd']:.1f}R)")
a4.metric("Final Balance", f"${bal_curve[-1]:,.2f}", f"{net_usd:+,.2f} ({net_pct:+.1f}% | {res['net_r']:+.1f}R)")

c_eq, c_mc = st.columns([1.0, 1.05])
with c_eq:
    eq_y = pd.Series(bal_curve) if use_compounding else pd.Series([0.0] + list(pd.Series(res["r_list"]).cumsum()))
    base_line = float(account_nav) if use_compounding else 0.0
    fig_eq = go.Figure()
    fig_eq.add_trace(go.Scatter(
        y=eq_y, mode="lines+markers",
        line=dict(color=T["secondary"] if net_usd >= 0 else T["danger"], width=2.2),
        name="Balance ($)" if use_compounding else "Cum R",
    ))
    fig_eq.add_hline(y=base_line, line_dash="dash", line_color="rgba(148,163,184,0.4)")
    fig_eq.update_layout(
        template="plotly_dark", paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(6,12,26,0.75)",
        height=280, margin=dict(l=10, r=10, t=28, b=10),
        title=f"{wf_view} {'Compounded Balance ($)' if use_compounding else 'Fixed R-Equity Curve'}",
    )
    st.plotly_chart(fig_eq, width="stretch")

with c_mc:
    rng = np.random.default_rng(42)
    r_pool = np.array(res["r_list"]) if len(res["r_list"]) >= 5 else np.array([-1.0, cfg.tp2_rr])
    sampled = rng.choice(r_pool, size=(500, 50), replace=True)
    paths = np.empty((500, 51))
    paths[:, 0] = account_nav
    paths[:, 1:] = account_nav * np.cumprod(1.0 + sampled * risk_pct, axis=1)
    p10, p50, p90 = np.percentile(paths, [10, 50, 90], axis=0)
    fig_mc = go.Figure()
    fig_mc.add_trace(go.Scatter(y=p90, line=dict(color=T["secondary"], dash="dot"), name=f"90th (${p90[-1]:,.0f})"))
    fig_mc.add_trace(go.Scatter(y=p10, line=dict(color=T["danger"], dash="dot"), fill="tonexty", fillcolor=f"rgba({T['primary_rgb']}, 0.10)", name=f"10th (${p10[-1]:,.0f})"))
    fig_mc.add_trace(go.Scatter(y=p50, line=dict(color=T["primary"], width=2.4), name=f"Median (${p50[-1]:,.0f})"))
    fig_mc.update_layout(template="plotly_dark", paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(6,12,26,0.75)", height=280, margin=dict(l=10, r=10, t=28, b=10), title="Bootstrap Monte Carlo (50 Trades · 500 Sims)")
    st.plotly_chart(fig_mc, width="stretch")

with st.expander(f"🗂️ {wf_view.upper()} TRADE LOG ({len(res['log'])} TRADES)", expanded=False):
    if res["log"]:
        log_df = pd.DataFrame(res["log"])
        if len(log_df) == len(risk_hist):
            log_df["Risk ($)"] = risk_hist
            log_df["PnL ($)"] = pnl_hist
            log_df["Balance ($)"] = bal_hist
        st.dataframe(log_df.iloc[::-1], width="stretch", hide_index=True)

# Immutable Forward Journal
with st.expander(f"📓 IMMUTABLE FORWARD PLAY JOURNAL ({len(st.session_state.signal_journal)} LOGGED)", expanded=bool(st.session_state.signal_journal)):
    if st.session_state.signal_journal:
        j_df = pd.DataFrame(st.session_state.signal_journal)
        st.dataframe(j_df.iloc[::-1], width="stretch", hide_index=True)
        open_ids = [r["ID"] for r in st.session_state.signal_journal if r["Status"] == "OPEN"]
        if open_ids:
            g1, g2, g3, g4 = st.columns([1.2, 1.0, 1.0, 1.2])
            pick_id = g1.selectbox("Grade Card", open_ids)
            if g2.button("✅ MARK WIN", width="stretch"):
                for item in st.session_state.signal_journal:
                    if item["ID"] == pick_id:
                        item["Status"], item["Net R"] = "WIN", round(float(item["Target R"]) - cfg.spread_r, 2)
                st.rerun()
            if g3.button("❌ MARK LOSS", width="stretch"):
                for item in st.session_state.signal_journal:
                    if item["ID"] == pick_id:
                        item["Status"], item["Net R"] = "LOSS", round(-1.0 - cfg.spread_r, 2)
                st.rerun()
            with g4:
                st.download_button("⬇️ EXPORT CSV", data=j_df.to_csv(index=False).encode("utf-8"), file_name=f"pitch_journal_{now_est.strftime('%Y%m%d')}.csv", mime="text/csv", width="stretch")
    else:
        st.caption("Click **📝 LOG PLAY CARD** above whenever you take an OANDA demo setup to track real forward expectancy.")
