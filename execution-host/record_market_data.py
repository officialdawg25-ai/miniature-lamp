"""Read-only MT5 market-data recorder (Phase 1 of the XAUUSD research programme).

Records, to local files only:
  - the symbol's broker terms (contract size, tick value, volume limits, swap rates, stop levels, margin for 0.01 lot),
  - account terms (leverage, margin-call and stop-out levels; no login number or name),
  - the broker server-clock offset, measured from a fresh tick,
  - tick bid/ask history (one gzip CSV per server day) and M1 bars with the broker's spread column (one gzip CSV per month),
  - data-quality counts, spread distributions by hour, daily-break evidence and SHA-256 checksums in manifest.json.

It never sends, checks or modifies orders, never contacts the platform and needs no HOST_TOKEN. It refuses to run on a non-demo account.

Usage (Windows, MT5 open and logged in to the demo account):
    py record_market_data.py --tick-days 30 --m1-days 365
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import gzip
import json
import os
import platform
import sys
import time

import recorder_logic as rl

UTC = dt.timezone.utc
DAY_MS = 86_400_000


def parse_args(argv=None):
    p = argparse.ArgumentParser(description="Read-only MT5 market-data recorder")
    p.add_argument("--symbol", default="XAUUSD")
    p.add_argument("--suffix", default=os.environ.get("SYMBOL_SUFFIX", ""))
    p.add_argument("--tick-days", type=int, default=30, help="server days of tick history to request (1-90)")
    p.add_argument("--m1-days", type=int, default=365, help="days of M1 bars to request (1-3650)")
    p.add_argument("--out", default="mt5_data")
    a = p.parse_args(argv)
    if not 1 <= a.tick_days <= 90:
        p.error("--tick-days must be between 1 and 90")
    if not 1 <= a.m1_days <= 3650:
        p.error("--m1-days must be between 1 and 3650")
    return a


def log(msg: str) -> None:
    print(time.strftime("%H:%M:%S"), msg, flush=True)


def connect(mt5):
    if not mt5.initialize():
        raise SystemExit(f"MT5 initialize failed: {mt5.last_error()}. Open MT5 and log in to the demo account first.")
    info = mt5.account_info()
    if info is None:
        raise SystemExit("MT5 has no logged-in account")
    if info.trade_mode != mt5.ACCOUNT_TRADE_MODE_DEMO:
        mt5.shutdown()
        raise SystemExit("REFUSING TO RUN: this MT5 account is not a demo account.")
    return info


def record_ticks(mt5, name, point, offset, start_day, days, out_dir, files):
    checker, hist, breaks = rl.TickChecker(), rl.SpreadHistogram(), rl.DailyBreakFinder()
    per_day = []
    os.makedirs(os.path.join(out_dir, "ticks"), exist_ok=True)
    for d in range(days):
        day = start_day + dt.timedelta(days=d)
        lo_ms = int(day.timestamp() * 1000)
        hi_ms = lo_ms + DAY_MS
        ticks = mt5.copy_ticks_range(name, day, day + dt.timedelta(days=1), mt5.COPY_TICKS_ALL)
        if ticks is None:
            per_day.append({"server_date": day.strftime("%Y-%m-%d"), "ticks": 0, "error": str(mt5.last_error())})
            continue
        rows = 0
        path = os.path.join(out_dir, "ticks", f"{name}_{day:%Y-%m-%d}.csv.gz")
        with gzip.open(path, "wt", newline="") as f:
            w = csv.writer(f)
            w.writerow(["server_time_msc", "utc_time_msc", "bid", "ask", "spread_points", "flags"])
            for t in ticks:
                ms = int(t["time_msc"])
                if not lo_ms <= ms < hi_ms:   # copy_ticks_range bounds are inclusive; keep each tick in exactly one day file
                    continue
                bid, ask = float(t["bid"]), float(t["ask"])
                usable = checker.add(ms, bid, ask)
                breaks.add(ms // 1000)
                sp = rl.spread_points(bid, ask, point) if usable else ""
                utc_ms = rl.to_utc_ms(ms, offset)
                if usable:
                    hour_ms = utc_ms if utc_ms is not None else ms
                    hist.add(dt.datetime.fromtimestamp(hour_ms / 1000, UTC).hour, sp)
                w.writerow([ms, "" if utc_ms is None else utc_ms, bid, ask, sp, int(t["flags"])])
                rows += 1
        if rows == 0:
            os.remove(path)
        else:
            files.append({"path": os.path.relpath(path, out_dir), "rows": rows})
        per_day.append({"server_date": day.strftime("%Y-%m-%d"), "ticks": rows})
        log(f"ticks {day:%Y-%m-%d}: {rows}")
    return {"quality": checker.as_dict(), "spread_by_hour": hist.summary(point), "daily_break": breaks.summary(), "per_day": per_day}


def record_m1(mt5, name, point, offset, start, end, out_dir, files):
    checker, hist = rl.RateChecker(), rl.SpreadHistogram()
    os.makedirs(os.path.join(out_dir, "m1"), exist_ok=True)
    month = dt.datetime(start.year, start.month, 1, tzinfo=UTC)
    per_month = []
    while month < end:
        nxt = dt.datetime(month.year + (month.month == 12), month.month % 12 + 1, 1, tzinfo=UTC)
        lo, hi = max(month, start), min(nxt, end)
        rates = mt5.copy_rates_range(name, mt5.TIMEFRAME_M1, lo, hi)
        rows = 0
        if rates is not None and len(rates):
            path = os.path.join(out_dir, "m1", f"{name}_{month:%Y-%m}.csv.gz")
            with gzip.open(path, "wt", newline="") as f:
                w = csv.writer(f)
                w.writerow(["server_time", "utc_time", "open", "high", "low", "close", "tick_volume", "spread_points", "real_volume"])
                lo_s, hi_s = int(lo.timestamp()), int(hi.timestamp())
                for r in rates:
                    t = int(r["time"])
                    if not lo_s <= t < hi_s:
                        continue
                    o, h, l, c = (float(r[k]) for k in ("open", "high", "low", "close"))
                    checker.add(t, o, h, l, c)
                    utc = None if offset is None else t - offset
                    sp = int(r["spread"])
                    hist.add(dt.datetime.fromtimestamp(utc if utc is not None else t, UTC).hour, sp)
                    w.writerow([t, "" if utc is None else utc, o, h, l, c, int(r["tick_volume"]), sp, int(r["real_volume"])])
                    rows += 1
            files.append({"path": os.path.relpath(path, out_dir), "rows": rows})
        per_month.append({"month": f"{month:%Y-%m}", "bars": rows, **({} if rates is not None else {"error": str(mt5.last_error())})})
        log(f"m1 {month:%Y-%m}: {rows}")
        month = nxt
    return {"quality": checker.as_dict(), "bar_spread_by_hour": hist.summary(point), "per_month": per_month,
            "note": "MT5 bar spread is the broker-reported spread for the bar (definition is broker dependent); tick spreads are authoritative"}


def main(argv=None) -> None:
    args = parse_args(argv)
    try:
        import MetaTrader5 as mt5  # Windows only
    except ImportError:
        raise SystemExit("The MetaTrader5 package is not installed (pip install MetaTrader5, Windows only).")
    account = connect(mt5)
    name = args.symbol.upper() + args.suffix
    info = mt5.symbol_info(name)
    if info is None or not mt5.symbol_select(name, True):
        raise SystemExit(f"Symbol {name} is not available. Set --suffix if your broker uses one.")
    tick = mt5.symbol_info_tick(name)
    now = time.time()
    offset = rl.estimate_server_offset(getattr(tick, "time", None), now)
    log(f"server offset: {offset}")

    spec = rl.extract_fields(info, rl.SPEC_FIELDS)
    acct = rl.extract_fields(account, rl.ACCOUNT_FIELDS)
    price = float(getattr(tick, "ask", 0) or getattr(info, "ask", 0) or 0)
    margin = mt5.order_calc_margin(mt5.ORDER_TYPE_BUY, name, 0.01, price) if price > 0 else None
    profit = mt5.order_calc_profit(mt5.ORDER_TYPE_BUY, name, 0.01, price, price + 1.0) if price > 0 else None
    checks = rl.calc_checks(spec, acct.get("currency"), margin, profit)

    run_id = dt.datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    out_dir = os.path.join(args.out, f"{args.symbol.upper()}_{run_id}")
    os.makedirs(out_dir, exist_ok=False)
    files: list[dict] = []

    off = offset["offset_seconds"]
    today_server = dt.datetime.fromtimestamp(int(getattr(tick, "time", now) or now), UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    ticks = record_ticks(mt5, name, spec["point"], off, today_server - dt.timedelta(days=args.tick_days), args.tick_days + 1, out_dir, files)
    m1_end = today_server + dt.timedelta(days=1)
    m1 = record_m1(mt5, name, spec["point"], off, m1_end - dt.timedelta(days=args.m1_days + 1), m1_end, out_dir, files)

    for f in files:
        f["sha256"] = rl.sha256_file(os.path.join(out_dir, f["path"]))
    term = mt5.terminal_info()
    here = os.path.dirname(os.path.abspath(__file__))
    manifest = {
        "recorder_version": rl.RECORDER_VERSION,
        "recorder_sha256": {n: rl.sha256_file(os.path.join(here, n)) for n in ("record_market_data.py", "recorder_logic.py")},
        "created_utc": dt.datetime.now(UTC).isoformat(), "symbol": args.symbol.upper(), "broker_symbol": name,
        "python": sys.version.split()[0], "platform": platform.platform(), "metatrader5_package": getattr(mt5, "__version__", None),
        "terminal": {k: getattr(term, k, None) for k in ("build", "name", "company", "connected")},
        "time_convention": {"server_offset": offset, "raw_columns": "server_time_msc / server_time are the broker's server clock written as epoch values",
                            "utc_columns": "raw minus the offset measured now; exact only while the broker's daylight-saving state matches; empty when the offset could not be measured",
                            "check": "ticks.daily_break shows the server-clock hour of each day's longest gap; a change between seasons means the offset changed"},
        "request": {"tick_days": args.tick_days, "m1_days": args.m1_days},
        "account_terms": acct, "symbol_terms": spec, "margin_0_01_lot_at_ask": margin, "profit_0_01_lot_per_1_00_move": profit,
        "consistency_warnings": checks, "ticks": ticks, "m1": m1, "files": files,
    }
    with open(os.path.join(out_dir, "manifest.json"), "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2, default=str)
    mt5.shutdown()
    log(f"done: {out_dir} ({len(files)} data files). Send manifest.json; keep the data files for the dataset build.")
    if checks:
        log("consistency warnings: " + "; ".join(checks))


if __name__ == "__main__":
    main()
