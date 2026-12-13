"""Export 1-4 Dec 2026 NIFTY research data + existing vs revised market-context comparison.
Causal: every per-minute value uses only data up to that minute's close."""
import csv
import dataclasses
import sys
from collections import defaultdict
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path

from sqlalchemy import text

from nifty.context.params import ContextParams
from nifty.context.series import _implied_vol, build_series
from nifty.db.context import load_day
from nifty.db.fut_flow import fut_flow_1m
from nifty.db.fut_volume import fut_contracts
from nifty.db.session import get_engine
from nifty.options.bs import years_to_expiry
from nifty.timeutil import Calendar

OUT = Path(sys.argv[1])
DAYS = [date(2026, 12, d) for d in (1, 2, 3, 4)]
IST = timedelta(hours=5, minutes=30)
BAR = timedelta(minutes=1)
OI_EPS_15 = 0.0025  # 15m futures OI change counted only beyond 0.25 % of OI
PX_EPS_15 = 10.0  # and price beyond 10 pts
OUT.mkdir(parents=True, exist_ok=True)
W: dict[str, csv.writer] = {}
FILES = []


def w(name, header, row):
    if name not in W:
        f = open(OUT / f"{name}.csv", "w", newline="")
        FILES.append(f)
        W[name] = csv.writer(f)
        W[name].writerow(header)
    W[name].writerow(row)


def ist(t):
    return (t.astimezone(UTC) + IST)


def r2(x, n=2):
    return "" if x is None else round(x, n)


def sg(x, eps):
    return 0 if x is None or abs(x) <= eps else (1 if x > 0 else -1)


DIR = {1: "Bullish", -1: "Bearish", 0: "Neutral"}


def day_bars(c, iid, d):
    s = datetime.combine(d, time(3, 45), UTC)
    rows = c.execute(text(
        "select distinct on (bar_start_utc) bar_start_utc, open, high, low, close, volume from bars "
        "where instrument_id=:i and timeframe='1m' and bar_start_utc>=:s and bar_start_utc<:e "
        "order by bar_start_utc, revision desc"), {"i": iid, "s": s, "e": s + timedelta(hours=6, minutes=15)})
    return {r[0].astimezone(UTC): r[1:] for r in rows}


def minute_oi(c, iid, d):
    s = datetime.combine(d, time(3, 45), UTC)
    rows = c.execute(text(
        "select date_trunc('minute', ts_exchange), (array_agg(oi order by ts_exchange desc))[1] from ticks "
        "where instrument_id=:i and ts_exchange>=:s and ts_exchange<:e and oi is not null group by 1"),
        {"i": iid, "s": s, "e": s + timedelta(hours=6, minutes=15)})
    return {r[0].astimezone(UTC): r[1] for r in rows}


def fut_ids(c, d):
    s = datetime.combine(d, time(3, 45), UTC)
    return [r[0] for r in c.execute(text(
        "select distinct instrument_id from bars where instrument_id like 'kite:NFO:NIFTY%FUT' and timeframe='1m' "
        "and bar_start_utc>=:s and bar_start_utc<:e order by 1"), {"s": s, "e": s + timedelta(hours=7)})]


def rule_level(s, w_min):
    """Port of web/src/context/alerts.ts ruleLevel."""
    if s.get("na_reason") or s.get("w_day") is None:
        return "na", 0
    sgn_ = (s["w_day"] > 0) - (s["w_day"] < 0)
    if s["bias"] == "BULLISH":
        return "signal", 1
    if s["bias"] == "BEARISH":
        return "signal", -1
    r = s.get("no_bias_reason") or ""
    lc = r.lower()
    if lc.startswith("before"):
        return "early", sgn_
    if "15m writing opposes" in lc:
        return "against", sgn_
    if "vix not high" in lc:
        return "vix_low", sgn_
    if "ce rich" in lc or "pe rich" in lc:
        return "overpriced", sgn_
    if lc.startswith("confirming"):
        return "confirming", sgn_
    a = abs(s["w_day"])
    if "iv n/a" in lc and a >= 0.8 * w_min:
        return "iv_na", sgn_
    if r and not lc.startswith("writing <") and a >= 0.8 * w_min:
        return "other", sgn_
    return ("borderline" if 0.8 * w_min <= a < w_min else "none"), sgn_


def first_at_or_before(d: dict, m):
    ks = [k for k in d if k <= m]
    return d[max(ks)] if ks else None


eng = get_engine()
cal = Calendar.load()
now = datetime.now(UTC)
summary_rows = []
for d in DAYS:
    with eng.connect() as c:
        inp = load_day(c, "NIFTY", d, now)
        spot = day_bars(c, "kite:NSE:NIFTY 50", d)
        vix = day_bars(c, "kite:NSE:INDIA VIX", d)
        day0 = datetime.combine(d, time(0), UTC)
        chosen = fut_contracts(c, day0, day0 + timedelta(days=1), cal, "volume").get(d)
        futs = {i: (day_bars(c, i, d), minute_oi(c, i, d)) for i in fut_ids(c, d)}
        flow = fut_flow_1m(c, datetime.combine(d, time(3, 45), UTC), datetime.combine(d, time(10, 0), UTC), cal, "volume")
    chosen_id = next((i for i in futs if chosen and i.endswith(chosen.split(":")[-1])), None)
    if not spot:
        print(f"{d}: no spot data, skipped")
        continue

    # --- raw tables ---------------------------------------------------------------------------
    for m, (o, h, l, cl, _v) in sorted(spot.items()):
        w("spot_1m", ["date", "time_ist", "open", "high", "low", "close"], [d, ist(m).strftime("%H:%M"), o, h, l, cl])
    for m, (o, h, l, cl, _v) in sorted(vix.items()):
        w("vix_1m", ["date", "time_ist", "open", "high", "low", "close"], [d, ist(m).strftime("%H:%M"), o, h, l, cl])
    for iid, (fb, foi) in futs.items():
        for m, (o, h, l, cl, v) in sorted(fb.items()):
            w("futures_1m", ["date", "time_ist", "contract", "used_for_vwap_flow", "open", "high", "low", "close", "volume", "oi_last_tick_in_minute"],
              [d, ist(m).strftime("%H:%M"), iid.split(":")[-1], iid == chosen_id, o, h, l, cl, v, r2(foi.get(m), 0)])
    for m in sorted(flow):
        b, s_ = flow[m]
        w("flow_1m", ["date", "time_ist", "buy_vol", "sell_vol", "delta", "imbalance"],
          [d, ist(m).strftime("%H:%M"), b, s_, b - s_, r2((b - s_) / (b + s_), 3) if b + s_ else ""])
    for o in inp.options:
        for m in sorted(o.close):
            sp = inp.spot.get(m)
            iv = None
            if sp is not None and inp.r is not None:
                iv = _implied_vol(o.close[m], sp, o.strike, years_to_expiry(o.expiry, m + BAR), inp.r, o.is_call)
            w("options_1m", ["date", "time_ist", "expiry", "strike", "type", "close", "oi", "iv_computed_pct",
                             "prev_session_close", "prev_session_oi"],
              [d, ist(m).strftime("%H:%M"), o.expiry, o.strike, "CE" if o.is_call else "PE", o.close[m],
               r2(o.oi.get(m), 0), r2(None if iv is None else iv * 100), o.prev_close, o.prev_oi])

    # --- existing context + variants ------------------------------------------------------------
    ser = {}
    for rule in ("iv", "oi"):
        p = ContextParams(writing=rule)
        _, s, _ = build_series(inp, p)
        ser[rule] = {x["t"]: x for x in s}
        track = None
        for x in s:
            lv, dr = rule_level(x, p.w_min)
            key = f"{lv}:{dr}"
            fire = False
            if not key.startswith("na:"):
                if track is None:
                    track = (key, x["t"])
                elif key != track[0] and x["t"] - track[1] >= 300:
                    track, fire = (key, x["t"]), True
            m = datetime.fromtimestamp(x["t"], UTC)
            w("context_existing_1m",
              ["date", "time_ist", "rule", "w_day", "w_roll_15m", "oi_chg_ce", "oi_chg_pe", "one_sided", "candidate",
               "bias", "no_bias_reason", "na_reason", "alert_level", "alert_dir", "vix", "vix_rank", "vix_high",
               "ce_atm_iv", "ce_verdict", "pe_atm_iv", "pe_verdict", "gap_pts", "intraday_move_pts", "exp_move_pts",
               "used_pct", "room_left_pts", "call_wall", "call_wall_oi", "put_wall", "put_wall_oi"],
              [d, ist(m).strftime("%H:%M"), rule, r2(x["w_day"]), r2(x["w_roll"]), r2(x["oi_ce"], 0), r2(x["oi_pe"], 0),
               x["one_sided"], x["candidate"], x["bias"], x["no_bias_reason"], x["na_reason"], lv, DIR[dr],
               r2(x["vix"]), r2(x["vix_rank"]), x["vix_high"], r2(x["ce"]["iv"]), x["ce"]["verdict"], r2(x["pe"]["iv"]),
               x["pe"]["verdict"], r2(x["gap_pts"]), r2(x["intraday_move_pts"]), r2(x["exp_move_pts"]), r2(x["used_pct"]),
               r2(x["room_left_pts"]), (x["call_wall"] or {}).get("strike"), r2((x["call_wall"] or {}).get("oi"), 0),
               (x["put_wall"] or {}).get("strike"), r2((x["put_wall"] or {}).get("oi"), 0)])
            if fire:
                w("alerts_existing", ["date", "time_ist", "rule", "level", "direction", "w_day", "no_bias_reason"],
                  [d, ist(m).strftime("%H:%M"), "OI+IV" if rule == "iv" else "Raw OI", lv, DIR[dr], r2(x["w_day"]), x["no_bias_reason"]])
    opn = dataclasses.replace(inp, options=[dataclasses.replace(o, prev_oi=None, prev_close=None) for o in inp.options])
    for rule in ("iv", "oi"):
        _, s, _ = build_series(opn, ContextParams(writing=rule))
        ser[f"{rule}_open"] = {x["t"]: x for x in s}

    # --- revised per-minute comparison ---------------------------------------------------------
    pc = inp.prev_close
    mins = sorted(spot)
    o0 = spot[mins[0]][0]
    gap = o0 - pc if pc else None
    fb, foi = futs.get(chosen_id, ({}, {}))
    pv = vv = 0.0
    vwap_hist: dict = {}
    hi15 = lo15 = hi30 = lo30 = None
    run_hi, run_lo = -1e18, 1e18
    oi_open = fpx_open = None
    for m in mins:
        o, h, l, cl, _ = spot[m]
        t = ist(m).strftime("%H:%M")
        run_hi, run_lo = max(run_hi, h), min(run_lo, l)
        if t == "09:29":
            hi15, lo15 = run_hi, run_lo
        if t == "09:44":
            hi30, lo30 = run_hi, run_lo
        fbar = fb.get(m)
        if fbar:
            pv += (fbar[1] + fbar[2] + fbar[3]) / 3 * fbar[4]
            vv += fbar[4]
        vwap = pv / vv if vv else None
        vwap_hist[m] = vwap
        v15 = vwap_hist.get(m - 15 * BAR)
        slope = vwap - v15 if vwap is not None and v15 is not None else None
        fcl = fbar[3] if fbar else None
        oi_now = first_at_or_before(foi, m)
        if oi_open is None and oi_now is not None and fcl is not None:
            oi_open, fpx_open = oi_now, fcl
        # gap fill: share of the gap given back so far (current, and the most at any point)
        fill = fill_max = None
        if gap and abs(gap) >= 20:  # small gaps make the share meaningless
            fill = (o0 - cl) / gap * 100
            fill_max = ((o0 - run_lo) if gap > 0 else (o0 - run_hi)) / gap * 100
        # futures buildup over last 15 minutes
        oi15 = first_at_or_before(foi, m - 15 * BAR)
        f15 = fb.get(m - 15 * BAR)
        build15 = "n/a"
        if oi_now and oi15 and fcl and f15:
            k = (sg(fcl - f15[3], PX_EPS_15), sg(oi_now - oi15, OI_EPS_15 * oi15))
            build15 = {(1, 1): "long buildup", (-1, 1): "short buildup", (1, -1): "short covering",
                       (-1, -1): "long unwinding"}.get(k, "flat")
        fl15 = [flow[k] for k in flow if m - 14 * BAR <= k <= m]
        b15, s15 = sum(x[0] for x in fl15), sum(x[1] for x in fl15)
        imb15 = (b15 - s15) / (b15 + s15) if b15 + s15 else None
        # price trend: vs prev close, vs 15m opening range (from 09:30), futures vs session VWAP
        checks = [sg(cl - pc, 5) if pc else 0,
                  (1 if cl > hi15 else -1 if cl < lo15 else 0) if hi15 is not None and t >= "09:30" else 0,
                  sg(fcl - vwap, 3) if fcl is not None and vwap is not None else 0]
        tot = sum(checks)
        trend = 1 if tot >= 2 else -1 if tot <= -2 else 0
        key = int(m.timestamp())
        g = {k: ser[k].get(key, {}) for k in ser}
        wi = g["iv"].get("w_day")
        lean = 0 if wi is None else (1 if wi >= 0.5 else -1 if wi <= -0.5 else 0)
        fut_dir = {"long buildup": 1, "short covering": 1, "short buildup": -1, "long unwinding": -1}.get(build15, 0)
        if t < "09:30":
            final = "Too early"
        elif trend == 0:
            final = "Neutral: stand aside"
        elif lean == -trend and fut_dir != trend:
            final = "Conflict: stand aside"
        elif lean == -trend:
            final = f"{DIR[trend]} (options disagree, futures agree)"
        elif fut_dir == trend:
            final = f"{DIR[trend]} (futures agree)"
        else:
            final = f"{DIR[trend]} (price only)"
        row = [d, t, cl, r2(pc), r2(gap), r2(fill, 1), r2(fill_max, 1), r2(hi15), r2(lo15), r2(hi30), r2(lo30),
               r2(fcl), r2(vwap), r2(slope), r2(oi_now, 0), r2(oi_now - oi_open if oi_now and oi_open else None, 0),
               r2(fcl - fpx_open if fcl and fpx_open else None), build15, r2(imb15, 3),
               r2(g["iv"].get("w_day")), r2(g["iv"].get("w_roll")), r2(g["iv_open"].get("w_day")),
               r2(g["oi"].get("w_day")), r2(g["oi"].get("w_roll")), r2(g["oi_open"].get("w_day")),
               *checks, DIR[trend], DIR[lean], DIR[fut_dir], final]
        w("comparison_1m",
          ["date", "time_ist", "spot", "prev_close", "gap_pts", "gap_fill_pct_now", "gap_fill_pct_max",
           "or15_high", "or15_low", "or30_high", "or30_low", "fut_close", "fut_session_vwap", "vwap_slope_15m_pts",
           "fut_oi", "fut_oi_chg_since_open", "fut_px_chg_since_open", "fut_buildup_15m", "flow_imbalance_15m",
           "oiiv_day_prevclose_base", "oiiv_roll15", "oiiv_day_0915_base", "rawoi_day_prevclose_base", "rawoi_roll15",
           "rawoi_day_0915_base", "chk_vs_prev_close", "chk_vs_or15", "chk_fut_vs_vwap",
           "price_trend", "options_lean_existing", "futures_15m", "final_signal"], row)
        if t >= "09:30" and t[-2:] in ("00", "15", "30", "45"):
            summary_rows.append((d, t, cl, DIR[trend], f"{DIR[lean]} ({r2(wi)})", f"{r2(g['oi_open'].get('w_day'))}",
                                 build15, r2(imb15, 2), r2(fill, 0), final))
    print(f"{d}: done ({len(mins)} min, futures {chosen_id}, options {len(inp.options)} series)")

for f in FILES:
    f.close()
with open(OUT / "comparison_15m.md", "w") as f:
    cur = None
    for r in summary_rows:
        if r[0] != cur:
            cur = r[0]
            f.write(f"\n## {cur}\n\n| Time | Spot | Price trend | Options lean (OI+IV, existing) | Raw OI from 09:15 | "
                    f"Futures 15m | Flow imb 15m | Gap fill % | Final signal |\n|---|---|---|---|---|---|---|---|---|\n")
        f.write("| " + " | ".join(str(x) for x in r[1:]) + " |\n")
print("wrote", sorted(p.name for p in OUT.iterdir()))
