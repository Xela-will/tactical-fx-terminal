import csv
from datetime import datetime, timedelta
import json
import os
from pathlib import Path
import sys

import pandas as pd
import pytz
import requests

from engine_v45 import build_v45_features, config_from_dict, resolve_auto_profile

# Practice-only endpoint (hardcoded so live real-money accounts can never be hit)
OANDA_BASE = "https://api-fxpractice.oanda.com/v3"
INSTRUMENT = "EUR_USD"
PAIR_LABEL = "EUR/USD"

RISK_PCT = float(os.getenv("RISK_PCT", "0.01"))          # 1.0% live NAV per trade
MAX_MARGIN_PCT = float(os.getenv("MAX_MARGIN_PCT", "0.30"))
DAILY_LOSS_CAP_PCT = float(os.getenv("DAILY_LOSS_CAP_PCT", "0.03"))
MAX_SPREAD_PIPS = float(os.getenv("MAX_SPREAD_PIPS", "3.5"))
COOLDOWN_HOURS = 3
MARGIN_RATE = 0.02                                       # OANDA US 50:1 FX leverage
DRY_RUN = os.getenv("DRY_RUN", "false").strip().lower() == "true"

STATE_FILE = Path("oanda_bot_state.json")
JOURNAL_FILE = Path("oanda_demo_journal.csv")
PRESETS_FILE = Path("tuned_presets.json")
EST_TZ = pytz.timezone("America/New_York")

JOURNAL_COLS = [
    "Trade_ID", "Open_Time_UTC", "Side", "Trigger", "Units",
    "Entry", "SL", "TP", "NAV_At_Entry", "Risk_USD",
    "Status", "Close_Time_UTC", "Close_Price", "PnL_USD", "Realized_R",
]


def load_eurusd_config():
    if PRESETS_FILE.exists():
        presets = json.loads(PRESETS_FILE.read_text(encoding="utf-8"))
        if PAIR_LABEL in presets:
            return config_from_dict(presets[PAIR_LABEL])
    return resolve_auto_profile("EURUSD=X")


def oanda_headers(token: str) -> dict:
    return {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}


def oanda_get(token: str, path: str, params: dict | None = None) -> dict:
    r = requests.get(f"{OANDA_BASE}{path}", headers=oanda_headers(token), params=params, timeout=20)
    r.raise_for_status()
    return r.json()


def oanda_post(token: str, path: str, payload: dict) -> dict:
    r = requests.post(f"{OANDA_BASE}{path}", headers=oanda_headers(token), json=payload, timeout=20)
    if r.status_code >= 400:
        raise RuntimeError(f"OANDA POST {path} failed ({r.status_code}): {r.text}")
    return r.json()


def fetch_oanda_h1_candles(token: str, count: int = 1500) -> pd.DataFrame:
    data = oanda_get(
        token,
        f"/instruments/{INSTRUMENT}/candles",
        params={"granularity": "H1", "count": count, "price": "M"},
    )
    rows = []
    for c in data.get("candles", []):
        if not c.get("complete", False):
            continue
        mid = c["mid"]
        rows.append({
            "time": pd.to_datetime(c["time"], utc=True),
            "Open": float(mid["o"]),
            "High": float(mid["h"]),
            "Low": float(mid["l"]),
            "Close": float(mid["c"]),
            "Volume": int(c.get("volume", 0)),
        })
    if len(rows) < 250:
        raise RuntimeError(f"Only {len(rows)} completed H1 candles returned from OANDA.")
    df = pd.DataFrame(rows).set_index("time").sort_index()
    return df[~df.index.duplicated(keep="first")]


def check_red_folder_news(now_utc: datetime) -> tuple[bool, str]:
    url = "https://nfs.faireconomy.media/ff_calendar_thisweek.json"
    try:
        r = requests.get(url, headers={"User-Agent": "Mozilla/5.0"}, timeout=10)
        if r.status_code != 200:
            return False, f"Calendar HTTP {r.status_code} (fail-open)"
        for ev in r.json():
            if str(ev.get("impact", "")).lower() != "high":
                continue
            ccy = str(ev.get("country", "")).upper()
            if ccy not in ("USD", "EUR"):
                continue
            dt_u = pd.to_datetime(ev.get("date", ""), utc=True).to_pydatetime()
            mins = (dt_u - now_utc).total_seconds() / 60.0
            if -30.0 <= mins <= 45.0:
                return True, f"[{ccy}] {ev.get('title', 'High Impact')} ({int(mins)}m)"
        return False, "Clear"
    except Exception as exc:
        return False, f"Calendar offline ({exc})"


def load_journal() -> list[dict]:
    if not JOURNAL_FILE.exists():
        return []
    with JOURNAL_FILE.open("r", encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def save_journal(rows: list[dict]) -> None:
    with JOURNAL_FILE.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=JOURNAL_COLS)
        writer.writeheader()
        writer.writerows(rows)


def sync_journal_outcomes(token: str, account_id: str) -> int:
    rows = load_journal()
    updated = 0
    for row in rows:
        if row.get("Status") != "OPEN" or not row.get("Trade_ID"):
            continue
        try:
            tr = oanda_get(token, f"/accounts/{account_id}/trades/{row['Trade_ID']}").get("trade", {})
            if tr.get("state") == "CLOSED":
                pl = float(tr.get("realizedPL", 0.0))
                risk_usd = max(float(row.get("Risk_USD") or 1.0), 1e-6)
                row["Status"] = "WIN" if pl > 0 else ("BE" if pl == 0 else "LOSS")
                row["Close_Time_UTC"] = str(tr.get("closeTime", ""))[:19]
                row["Close_Price"] = str(tr.get("averageClosePrice", ""))
                row["PnL_USD"] = f"{pl:+.2f}"
                row["Realized_R"] = f"{(pl / risk_usd):+.2f}"
                updated += 1
        except Exception as exc:
            print(f"[Journal Sync Warning] Trade {row['Trade_ID']}: {exc}")
    if updated > 0 or (not JOURNAL_FILE.exists() and rows):
        save_journal(rows)
    return updated


def send_telegram(text: str) -> None:
    tg_token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    tg_chat = os.getenv("TELEGRAM_CHAT_ID", "").strip()
    if not (tg_token and tg_chat):
        return
    try:
        requests.post(
            f"https://api.telegram.org/bot{tg_token}/sendMessage",
            json={"chat_id": tg_chat, "text": text, "parse_mode": "HTML"},
            timeout=10,
        )
    except Exception as exc:
        print(f"[Telegram Warning] {exc}")


def main() -> int:
    token = os.getenv("OANDA_API_TOKEN", "").strip()
    account_id = os.getenv("OANDA_ACCOUNT_ID", "").strip()
    if not token or not account_id:
        print("ERROR: Missing OANDA_API_TOKEN or OANDA_ACCOUNT_ID environment secrets.")
        return 1

    now_utc = datetime.now(pytz.UTC)
    now_est = now_utc.astimezone(EST_TZ)
    cfg = load_eurusd_config()
    print(f"=== OANDA Practice Bot | {now_est.strftime('%Y-%m-%d %H:%M EST')} | DRY_RUN={DRY_RUN} ===")
    print(f"Preset: {cfg.entry_mode} | {cfg.sl_mode}@{cfg.sl_mult} | partial={cfg.use_partial} | TP={cfg.tp2_rr}R")

    # 1. Sync existing demo journal trades against OANDA
    synced = sync_journal_outcomes(token, account_id)
    if synced:
        print(f"Synced {synced} closed trade(s) into {JOURNAL_FILE}.")

    # 2. Fetch live OANDA Practice NAV (auto-compounding) & open positions
    acct = oanda_get(token, f"/accounts/{account_id}/summary")["account"]
    nav = float(acct["NAV"])
    balance = float(acct["balance"])
    print(f"OANDA Practice NAV: ${nav:,.2f} (Balance: ${balance:,.2f})")

    open_trades = oanda_get(token, f"/accounts/{account_id}/openTrades").get("trades", [])
    eur_open = [t for t in open_trades if t.get("instrument") == INSTRUMENT]
    if eur_open:
        print(f"HOLD: {len(eur_open)} open {INSTRUMENT} trade(s) already active. Skipping new entry.")
        return 0

    # 3. Check 3-hour cooldown & -3% daily loss cap
    closed_resp = oanda_get(
        token,
        f"/accounts/{account_id}/trades",
        params={"state": "CLOSED", "instrument": INSTRUMENT, "count": 25},
    ).get("trades", [])
    today_est = now_est.date()
    daily_pl = 0.0
    last_close_utc = None
    for tr in closed_resp:
        ct_str = tr.get("closeTime")
        if not ct_str:
            continue
        ct_utc = pd.to_datetime(ct_str, utc=True).to_pydatetime()
        if last_close_utc is None or ct_utc > last_close_utc:
            last_close_utc = ct_utc
        if ct_utc.astimezone(EST_TZ).date() == today_est:
            daily_pl += float(tr.get("realizedPL", 0.0))

    if daily_pl <= -(nav * DAILY_LOSS_CAP_PCT):
        print(f"HALT: Daily loss cap reached (${daily_pl:+.2f} <= -${nav * DAILY_LOSS_CAP_PCT:.2f}).")
        return 0
    if last_close_utc and (now_utc - last_close_utc) < timedelta(hours=COOLDOWN_HOURS):
        mins_left = int((timedelta(hours=COOLDOWN_HOURS) - (now_utc - last_close_utc)).total_seconds() // 60)
        print(f"COOLDOWN: Last trade closed < {COOLDOWN_HOURS}h ago ({mins_left}m remaining).")
        return 0

    # 4. Friday afternoon weekend-gap guard (no fresh trades after 14:00 EST Friday)
    if now_est.weekday() == 4 and (now_est.hour + now_est.minute / 60.0) >= 14.0:
        print("WEEKEND GUARD: Past Friday 14:00 EST cutoff. Skipping new entries.")
        return 0
    if now_est.weekday() in (5, 6):
        print("WEEKEND GUARD: FX market closed/reopening. Skipping.")
        return 0

    # 5. Fetch completed OANDA H1 candles & compute v4.5 features
    raw = fetch_oanda_h1_candles(token, count=1500)
    feat = build_v45_features(raw)
    bar = feat.iloc[-1]
    bar_ts = bar.name
    bar_iso = bar_ts.isoformat()

    # Check candle freshness (open time of just-closed H1 candle should be 60-110m ago)
    age_mins = (now_utc - bar_ts.to_pydatetime()).total_seconds() / 60.0
    state = json.loads(STATE_FILE.read_text(encoding="utf-8")) if STATE_FILE.exists() else {}
    print(
        f"Latest Closed H1 Bar: {bar_ts.strftime('%Y-%m-%d %H:%M UTC')} (age {age_mins:.0f}m) | "
        f"Close={bar['Close']:.5f} | Stance={int(bar['stance'])} | "
        f"BullSweep={bool(bar['bull_sweep'])} | BearSweep={bool(bar['bear_sweep'])} | "
        f"InSess={bool(bar['in_sess'])} | Walking={bool(bar['walking'])}"
    )

    if state.get("last_processed_candle") == bar_iso and not DRY_RUN:
        print("SKIP: Already processed this closed H1 candle.")
        return 0
    if age_mins > 115.0:
        print(f"SKIP: Latest completed candle is stale ({age_mins:.0f}m old).")
        return 0

    # Save processed candle marker (skip writing during dry run)
    if not DRY_RUN:
        state["last_processed_candle"] = bar_iso
        state["last_run_utc"] = now_utc.strftime("%Y-%m-%dT%H:%M:%SZ")
        STATE_FILE.write_text(json.dumps(state, indent=2), encoding="utf-8")

    # 6. Evaluate v4.5 trigger conditions
    if not bool(bar["in_sess"]) or bool(bar["walking"]) or float(bar["atr"]) <= 0:
        print("STANDBY: Outside London/NY session or Walking Pace filter active.")
        return 0

    b_trig = bool(bar["bull_sweep"]) if cfg.entry_mode == "sweeps_only" else bool(bar["bull_sweep"] or bar["bull_tempo"])
    s_trig = bool(bar["bear_sweep"]) if cfg.entry_mode == "sweeps_only" else bool(bar["bear_sweep"] or bar["bear_tempo"])
    go_long = (int(bar["stance"]) == 1) and b_trig
    go_short = (int(bar["stance"]) == -1) and s_trig

    if not (go_long or go_short):
        print("STANDBY: No confirmed EUR/USD 1H Pitch Command signal on this close.")
        return 0

    # 7. Red-Folder News Shield
    news_blocked, news_note = check_red_folder_news(now_utc)
    if news_blocked:
        print(f"NEWS SHIELD BLOCK: {news_note}")
        return 0

    # 8. Live OANDA Bid/Ask, Spread Gate & Structural Bracket Calculation
    px_data = oanda_get(token, f"/accounts/{account_id}/pricing", params={"instruments": INSTRUMENT})["prices"][0]
    bid = float(px_data["bids"][0]["price"])
    ask = float(px_data["asks"][0]["price"])
    spread_pips = (ask - bid) / 0.0001
    if spread_pips > MAX_SPREAD_PIPS:
        print(f"SPREAD GUARD BLOCK: Live spread {spread_pips:.2f} pips > {MAX_SPREAD_PIPS} pips.")
        return 0

    atr = float(bar["atr"])
    live_entry = ask if go_long else bid
    if abs(live_entry - float(bar["Close"])) > (atr * 0.75):
        print("SLIPPAGE GUARD BLOCK: Live quote drifted > 0.75x ATR away from closed signal candle.")
        return 0

    if cfg.sl_mode == "fixed_atr":
        sl_dist = max(atr * cfg.sl_mult, atr * 0.5)
        sl_px = (live_entry - sl_dist) if go_long else (live_entry + sl_dist)
    else:
        raw_sl = (float(bar["Low"]) - atr * cfg.sl_mult) if go_long else (float(bar["High"]) + atr * cfg.sl_mult)
        sl_dist = max((live_entry - raw_sl) if go_long else (raw_sl - live_entry), atr * 0.5)
        sl_px = (live_entry - sl_dist) if go_long else (live_entry + sl_dist)

    tp_px = (live_entry + sl_dist * cfg.tp2_rr) if go_long else (live_entry - sl_dist * cfg.tp2_rr)

    # Compounded 1% NAV sizing capped by 30% max margin
    risk_usd = nav * RISK_PCT
    units_by_risk = risk_usd / sl_dist
    units_by_margin = (nav * MAX_MARGIN_PCT) / (live_entry * MARGIN_RATE)
    units = int(min(units_by_risk, units_by_margin))
    if units < 1:
        print("SIZE GUARD: Computed units < 1.")
        return 0

    signed_units = units if go_long else -units
    side_txt = "LONG" if go_long else "SHORT"
    trig_txt = ("ATK SWEEP" if bool(bar["bull_sweep"]) else "ATK TEMPO") if go_long else ("DEF SWEEP" if bool(bar["bear_sweep"]) else "DEF TEMPO")

    order_payload = {
        "order": {
            "type": "MARKET",
            "instrument": INSTRUMENT,
            "units": str(signed_units),
            "timeInForce": "FOK",
            "positionFill": "DEFAULT",
            "stopLossOnFill": {"price": f"{sl_px:.5f}", "timeInForce": "GTC"},
            "takeProfitOnFill": {"price": f"{tp_px:.5f}", "timeInForce": "GTC"},
        }
    }

    print(
        f"SIGNAL ARMED: {side_txt} {INSTRUMENT} | {units} units | Entry~{live_entry:.5f} | "
        f"SL={sl_px:.5f} ({sl_dist / 0.0001:.1f}p) | TP={tp_px:.5f} ({cfg.tp2_rr}R) | Risk=${risk_usd:.2f}"
    )

    if DRY_RUN:
        print("DRY_RUN=true -> Order NOT submitted. Payload:")
        print(json.dumps(order_payload, indent=2))
        return 0

    resp = oanda_post(token, f"/accounts/{account_id}/orders", order_payload)
    fill = resp.get("orderFillTransaction")
    if not fill:
        print(f"ORDER NOT FILLED: {json.dumps(resp)}")
        return 0

    fill_px = float(fill.get("price", live_entry))
    trade_id = str(fill.get("tradeOpened", {}).get("tradeID", fill.get("id", "")))
    actual_risk = abs(fill_px - sl_px) * units

    rows = load_journal()
    rows.append({
        "Trade_ID": trade_id,
        "Open_Time_UTC": now_utc.strftime("%Y-%m-%d %H:%M:%S"),
        "Side": side_txt,
        "Trigger": trig_txt,
        "Units": units,
        "Entry": f"{fill_px:.5f}",
        "SL": f"{sl_px:.5f}",
        "TP": f"{tp_px:.5f}",
        "NAV_At_Entry": f"{nav:.2f}",
        "Risk_USD": f"{actual_risk:.2f}",
        "Status": "OPEN",
        "Close_Time_UTC": "",
        "Close_Price": "",
        "PnL_USD": "",
        "Realized_R": "",
    })
    save_journal(rows)
    print(f"FILLED Trade #{trade_id} @ {fill_px:.5f} and logged to {JOURNAL_FILE}.")

    send_telegram(
        f"🤖 <b>OANDA DEMO AUTO-FILL // EUR/USD 1H ({side_txt})</b>\n"
        f"Trigger: <b>{trig_txt}</b> | Trade ID: <code>{trade_id}</code>\n"
        f"🎯 Fill: <code>{fill_px:.5f}</code> | 🛑 SL: <code>{sl_px:.5f}</code> | 🏆 TP ({cfg.tp2_rr}R): <code>{tp_px:.5f}</code>\n"
        f"📏 Size: <b>{units:,} units</b> | NAV: ${nav:,.2f} | Risk: ${actual_risk:.2f} (1%)"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
