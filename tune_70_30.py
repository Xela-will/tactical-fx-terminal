from itertools import product
import json
import pandas as pd
from engine_v45 import WATCHLIST, ProfileConfig, build_v45_features, fetch_ohlc, simulate_v45

GRID = {
    "entry_mode": ["sweeps_only", "sweep_and_tempo"],
    "sl_mode": ["wick", "fixed_atr"],
    "sl_mult_wick": [0.35],
    "sl_mult_atr": [1.5, 2.0],
    "use_partial": [False, True],
    "tp1_rr": [1.0, 1.5],
    "tp2_rr": [1.5, 1.8, 2.5, 3.0],
}

def main():
    summary = []
    presets = {}

    for label, sym in WATCHLIST.items():
        raw = fetch_ohlc(sym, interval="1h", period="730d")
        if raw is None:
            print(f"[SKIP] {label}")
            continue
        feat = build_v45_features(raw)
        split = int(len(feat) * 0.70)
        train_df, blind_df = feat.iloc[:split], feat.iloc[split:]

        best_cfg, best_train, best_score = None, None, -1e9
        seen = set()
        for em, sm, part, tp1, tp2 in product(
            GRID["entry_mode"], GRID["sl_mode"], GRID["use_partial"], GRID["tp1_rr"], GRID["tp2_rr"]
        ):
            eff_tp1 = tp1 if part else 1.0
            if part and eff_tp1 >= tp2:
                continue
            mults = GRID["sl_mult_atr"] if sm == "fixed_atr" else GRID["sl_mult_wick"]
            for mult in mults:
                key = (em, sm, mult, part, eff_tp1, tp2)
                if key in seen:
                    continue
                seen.add(key)

                cfg = ProfileConfig("Tuned 70:30", em, sm, mult, part, eff_tp1, tp2, 0.06, 1.5)
                res = simulate_v45(train_df, cfg)
                # Score by Profit Factor + mild trade-count bonus, penalizing deep drawdowns
                if res["trades"] >= 20 and res["net_r"] > 0:
                    score = res["pf"] + (0.002 * min(res["trades"], 100)) + (0.03 * res["max_dd"])
                    if score > best_score:
                        best_score, best_train, best_cfg = score, res, cfg

        if best_cfg is None:
            summary.append({
                "Pitch": label, "Status": "BENCH", "Train R (N)": "No +R cfg",
                "Blind R (N)": "—", "Blind PF": 0.0, "Blind WR%": 0.0, "Blind DD": 0.0, "Preset": "—"
            })
            continue

        blind = simulate_v45(blind_df, best_cfg)
        passed = blind["net_r"] > 0 and blind["pf"] >= 1.15 and blind["trades"] >= 10
        presets[label] = best_cfg.__dict__
        summary.append({
            "Pitch": label,
            "Status": "PASS" if passed else "BENCH",
            "Train R (N)": f"{best_train['net_r']:+.1f}R ({best_train['trades']})",
            "Blind R (N)": f"{blind['net_r']:+.1f}R ({blind['trades']})",
            "Blind PF": blind["pf"],
            "Blind WR%": blind["wr"],
            "Blind DD": f"{blind['max_dd']:.1f}R",
            "Preset": f"{best_cfg.entry_mode}/{best_cfg.sl_mode}@{best_cfg.sl_mult} p={best_cfg.use_partial}({best_cfg.tp1_rr})->{best_cfg.tp2_rr}R",
        })

    with open("tuned_presets.json", "w", encoding="utf-8") as f:
        json.dump(presets, f, indent=2)

    df_out = pd.DataFrame(summary).sort_values(by=["Status", "Blind PF"], ascending=[False, False])
    print("\n=== 70:30 WALK-FORWARD AUTO-TUNER (1H · 730D · FULL v4.5 GOAL LINES) ===")
    print(df_out.to_string(index=False))

if __name__ == "__main__":
    main()
