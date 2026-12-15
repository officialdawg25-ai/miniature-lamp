"""Pure logic for the read-only MT5 market-data recorder (record_market_data.py).

No MetaTrader5 or numpy import, so every function here can be unit-tested on any machine. Nothing in this module or in the recorder
places, checks or modifies orders: the recorder only reads symbol terms, account terms, ticks and bars, and writes local files.

Time convention. MT5 returns tick and bar times as "server time written as if it were UTC" (epoch seconds of the broker's server clock).
The recorder keeps that raw value and adds a UTC column computed with the offset measured at recording time. A broker that follows
daylight saving shifts its offset during the year, so the UTC column is only exact for the season in which it was measured; the
daily-break evidence (largest intraday gap per day, in server time) shows whether and when the offset changed historically.
"""
from __future__ import annotations

import hashlib
import math
from collections import Counter, defaultdict

RECORDER_VERSION = "mt5-recorder-v1"

# Symbol terms that matter for costs, sizing and execution. Read with getattr; a missing attribute is recorded as None, never guessed.
SPEC_FIELDS = (
    "name", "description", "path", "currency_base", "currency_profit", "currency_margin", "digits", "point",
    "spread", "spread_float", "trade_contract_size", "trade_tick_size", "trade_tick_value", "trade_tick_value_profit",
    "trade_tick_value_loss", "volume_min", "volume_step", "volume_max", "volume_limit", "swap_mode", "swap_long", "swap_short",
    "swap_rollover3days", "trade_stops_level", "trade_freeze_level", "trade_calc_mode", "trade_mode", "trade_exemode",
    "filling_mode", "expiration_mode", "order_mode", "margin_initial", "margin_maintenance", "margin_hedged",
)
# Account terms. Login number and holder name are deliberately not recorded.
ACCOUNT_FIELDS = ("server", "company", "currency", "leverage", "trade_mode", "margin_so_mode", "margin_so_call", "margin_so_so", "limit_orders")

OFFSET_STEP_SECONDS = 900          # broker offsets are whole quarter hours
MAX_TICK_STALENESS_SECONDS = 120   # an older last tick cannot establish the offset (market closed or feed stalled)
BREAK_MIN_SECONDS = 30 * 60        # a gap at least this long counts as a session break ...
BREAK_MAX_SECONDS = 6 * 3600       # ... unless it is longer than this (weekends and holiday closures)


def extract_fields(obj, fields) -> dict:
    out = {}
    for f in fields:
        v = getattr(obj, f, None)
        if isinstance(v, float) and not math.isfinite(v):
            v = None
        out[f] = v
    return out


def estimate_server_offset(last_tick_server_epoch: int | float | None, now_utc_epoch: float,
                           max_staleness: int = MAX_TICK_STALENESS_SECONDS) -> dict:
    """Offset = server clock minus UTC, rounded to a quarter hour. Only trusted when the last tick is fresh: the residual after
    rounding is the tick's age, and a residual above max_staleness means the market is closed or the feed is stale."""
    if not last_tick_server_epoch:
        return {"offset_seconds": None, "reason": "no last tick"}
    diff = float(last_tick_server_epoch) - float(now_utc_epoch)
    offset = int(round(diff / OFFSET_STEP_SECONDS) * OFFSET_STEP_SECONDS)
    residual = diff - offset
    # A fresh tick is slightly in the past, so residual is in (-max_staleness, small positive clock skew].
    if residual < -max_staleness or residual > 30:
        return {"offset_seconds": None, "reason": f"last tick not fresh (residual {residual:.0f} s); record during market hours", "raw_difference_seconds": diff}
    return {"offset_seconds": offset, "reason": "measured from a fresh tick", "raw_difference_seconds": diff, "tick_age_seconds": -residual}


def to_utc_ms(server_ms: int, offset_seconds: int | None) -> int | None:
    return None if offset_seconds is None else int(server_ms) - offset_seconds * 1000


def spread_points(bid: float, ask: float, point: float) -> int:
    return int(round((ask - bid) / point))


def nearest_rank(counter: Counter, q: float):
    """Nearest-rank percentile of a value->count histogram (exact for integer spreads in points)."""
    n = sum(counter.values())
    if n == 0:
        return None
    rank = max(1, math.ceil(q * n))
    seen = 0
    for v in sorted(counter):
        seen += counter[v]
        if seen >= rank:
            return v
    return max(counter)


class SpreadHistogram:
    """Exact spread distribution by UTC hour, stored as counts per spread in points (constant memory for millions of ticks)."""

    def __init__(self):
        self.by_hour: dict[int, Counter] = defaultdict(Counter)

    def add(self, hour: int, points: int, count: int = 1) -> None:
        self.by_hour[hour][points] += count

    def summary(self, point: float) -> list[dict]:
        rows = []
        for hour in sorted(self.by_hour):
            c = self.by_hour[hour]
            n = sum(c.values())
            mean = sum(v * k for v, k in c.items()) / n
            rows.append({"utc_hour": hour, "n": n, "mean_price": round(mean * point, 6),
                         **{f"p{int(q * 100)}_price": round(nearest_rank(c, q) * point, 6) for q in (0.5, 0.9, 0.99)},
                         "min_price": round(min(c) * point, 6), "max_price": round(max(c) * point, 6)})
        return rows


class TickChecker:
    """Data-quality counts for a tick stream in arrival order. Duplicated timestamps are normal in tick data and only counted."""

    def __init__(self):
        self.n = 0
        self.invalid_price = 0      # missing, non-finite or non-positive bid/ask
        self.negative_spread = 0    # ask < bid
        self.zero_spread = 0
        self.out_of_order = 0       # time_msc lower than the previous tick
        self.same_time = 0
        self.first_ms = None
        self.last_ms = None

    def add(self, time_msc: int, bid: float, ask: float) -> bool:
        """Returns True when the tick has a usable bid and ask."""
        self.n += 1
        if self.last_ms is not None:
            if time_msc < self.last_ms:
                self.out_of_order += 1
            elif time_msc == self.last_ms:
                self.same_time += 1
        if self.first_ms is None:
            self.first_ms = time_msc
        self.last_ms = time_msc if self.last_ms is None else max(self.last_ms, time_msc)
        ok = all(isinstance(x, (int, float)) and math.isfinite(x) and x > 0 for x in (bid, ask))
        if not ok:
            self.invalid_price += 1
            return False
        if ask < bid:
            self.negative_spread += 1
        elif ask == bid:
            self.zero_spread += 1
        return True

    def as_dict(self) -> dict:
        return {k: getattr(self, k) for k in ("n", "invalid_price", "negative_spread", "zero_spread", "out_of_order", "same_time", "first_ms", "last_ms")}


class RateChecker:
    """Checks on M1 bars: OHLC consistency, ordering, duplicates, and gaps longer than 5 minutes (reported, not judged:
    weekends, the daily break and holidays are legitimate gaps)."""

    def __init__(self, bar_seconds: int = 60, gap_report_seconds: int = 300, keep_longest: int = 20):
        self.bar_seconds, self.gap_report_seconds, self.keep_longest = bar_seconds, gap_report_seconds, keep_longest
        self.n = 0
        self.invalid_ohlc = 0
        self.duplicate = 0
        self.out_of_order = 0
        self.gaps = 0
        self.longest: list[tuple[int, int]] = []   # (gap_seconds, server_time_of_bar_after_gap)
        self.prev = None

    def add(self, t: int, o: float, h: float, l: float, c: float) -> None:
        self.n += 1
        vals = (o, h, l, c)
        if not all(math.isfinite(x) and x > 0 for x in vals) or h < max(o, c, l) or l > min(o, c, h):
            self.invalid_ohlc += 1
        if self.prev is not None:
            if t == self.prev:
                self.duplicate += 1
            elif t < self.prev:
                self.out_of_order += 1
            else:
                delta = t - self.prev   # seconds between consecutive bar opens; 60 when no bar is missing
                if delta > self.gap_report_seconds:
                    self.gaps += 1
                    self.longest.append((delta, t))
                    self.longest.sort(reverse=True)
                    del self.longest[self.keep_longest:]
        self.prev = t if self.prev is None else max(self.prev, t)

    def as_dict(self) -> dict:
        return {"n": self.n, "invalid_ohlc": self.invalid_ohlc, "duplicate": self.duplicate, "out_of_order": self.out_of_order,
                "gaps_over_5_min": self.gaps, "longest_gaps": [{"seconds": s, "bar_after_gap_server_epoch": t} for s, t in self.longest]}


class DailyBreakFinder:
    """For each server-calendar day, the longest gap between consecutive ticks that starts on that day and lasts between
    BREAK_MIN_SECONDS and BREAK_MAX_SECONDS (it may end after server midnight, as gold's break does on GMT+2/+3 servers). For gold this is the
    daily maintenance break around the rollover. If the break's server-clock start hour moves between seasons, the broker's server
    clock follows daylight saving and one measured offset does not convert all history."""

    def __init__(self, min_gap: int = BREAK_MIN_SECONDS, max_gap: int = BREAK_MAX_SECONDS):
        self.min_gap, self.max_gap = min_gap, max_gap
        self.best: dict[str, tuple[int, int]] = {}   # server date -> (gap_seconds, gap_start_server_epoch)
        self.prev = None

    def add(self, server_epoch: int) -> None:
        if self.prev is not None and server_epoch > self.prev:
            gap = server_epoch - self.prev
            day = _server_date(self.prev)
            if self.min_gap <= gap <= self.max_gap and gap > self.best.get(day, (0, 0))[0]:
                self.best[day] = (gap, self.prev)
        self.prev = server_epoch if self.prev is None else max(self.prev, server_epoch)

    def summary(self) -> dict:
        starts = Counter()
        days = []
        for day in sorted(self.best):
            gap, start = self.best[day]
            hhmm = _server_hhmm(start)
            starts[hhmm[:2]] += 1
            days.append({"server_date": day, "break_start_server": hhmm, "break_minutes": round(gap / 60)})
        return {"days_with_break": len(days), "break_start_hour_counts_server": dict(sorted(starts.items())), "by_day": days}


def _server_date(epoch: int) -> str:
    import datetime as _dt
    return _dt.datetime.fromtimestamp(int(epoch), _dt.timezone.utc).strftime("%Y-%m-%d")


def _server_hhmm(epoch: int) -> str:
    import datetime as _dt
    return _dt.datetime.fromtimestamp(int(epoch), _dt.timezone.utc).strftime("%H:%M")


def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def calc_checks(spec: dict, account_currency: str | None, margin_001: float | None, profit_1usd_001: float | None) -> list[str]:
    """Cross-checks between reported terms. Returns human-readable warnings; an empty list means consistent."""
    warn = []
    cs, ts, tv = spec.get("trade_contract_size"), spec.get("trade_tick_size"), spec.get("trade_tick_value")
    # When profits are paid in the account currency, one tick on one lot is worth contract_size x tick_size.
    if cs and ts and tv and account_currency and spec.get("currency_profit") == account_currency:
        implied = cs * ts
        if abs(implied - tv) / implied > 0.01:
            warn.append(f"tick value {tv} differs from contract_size x tick_size = {implied}")
    if profit_1usd_001 is not None and cs:
        expected = cs * 0.01 * 1.0
        if abs(profit_1usd_001 - expected) / expected > 0.01:
            warn.append(f"profit for a 1.00 price move at 0.01 lot is {profit_1usd_001}, expected {expected} from contract size")
    if margin_001 is None:
        warn.append("margin for 0.01 lot could not be calculated")
    if spec.get("swap_long") is None or spec.get("swap_short") is None:
        warn.append("swap rates not reported")
    return warn
