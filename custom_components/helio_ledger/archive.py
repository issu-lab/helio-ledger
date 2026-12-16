"""Portable CSV versions 1 and 2. No HA or producer dependencies."""

import csv
import io
import math
from copy import deepcopy
from datetime import datetime

from .model import METRICS, ORIGINS, add, duration, following, key, start
from .pricing import RATES, rate

HEADER = [
    "version",
    "month",
    "status",
    "snapshot_at",
    "metric",
    "covered_seconds",
    *ORIGINS,
]


def encode(months, now, prices=None):
    buf = io.StringIO(newline="")
    writer = csv.writer(buf)
    writer.writerow(HEADER if prices is None else HEADER + list(RATES))
    for k, row in sorted(months.items()):
        if not row:
            continue
        for m in METRICS:
            v = row.get(m, {})
            writer.writerow(
                [
                    1 if prices is None else 2,
                    k,
                    "open" if k == key(now) else "closed",
                    now.isoformat(),
                    m,
                    v.get("seconds"),
                    *(v.get("energy", {}).get(o) for o in ORIGINS),
                ]
                + ([] if prices is None else [prices.get(k, {}).get(r) for r in RATES])
            )
    return buf.getvalue()


def decode(text, now, prices=None):
    if len(text) > 2_000_000:
        raise ValueError("CSV too large")
    rows = csv.reader(io.StringIO(text.lstrip("\ufeff")), strict=True)
    header = next(rows, None)
    if prices is None:
        prices = {}
    v2 = header == HEADER + list(RATES)
    if not v2 and header != HEADER:
        raise ValueError("Invalid HelioLedger CSV header")
    seen = set()
    months = {}
    snapshot = None
    for idx, row in enumerate(rows, 2):
        if len(row) != len(header):
            raise ValueError(f"Incorrect width at row {idx}")
        version, k, status, stamp, m, seconds, *values = row
        if v2:
            pair = {r: rate(v) for r, v in zip(RATES, values[-2:]) if v}
            if prices.setdefault(k, pair) != pair:
                raise ValueError("Inconsistent monthly prices")
            values = values[:-2]
        dt = datetime.fromisoformat(stamp)
        if (
            dt.utcoffset() is None
            or dt.timestamp() > now.timestamp()
            or (snapshot and stamp != snapshot)
        ):
            raise ValueError("Invalid snapshot")
        snapshot = stamp
        local = dt.astimezone(now.tzinfo)
        if (
            version != ("2" if v2 else "1")
            or not ("1970-01" <= k <= "9998-12")
            or key(start(k, now.tzinfo)) != k
            or k > key(local)
            or m not in METRICS
            or (k, m) in seen
        ):
            raise ValueError(f"Invalid or duplicate record at row {idx}")
        if status != ("open" if k == key(local) else "closed"):
            raise ValueError("Inconsistent status")
        seen.add((k, m))
        record = months.setdefault(k, {})
        energy = {o: float(v) for o, v in zip(ORIGINS, values, strict=True) if v}
        sec = float(seconds) if seconds else None
        if any(not math.isfinite(v) or v < 0 or v > 1e12 for v in energy.values()):
            raise ValueError("Invalid energy")
        if sec is not None and (
            not energy or not 0 <= sec <= duration(k, local) + 0.01
        ):
            raise ValueError("Invalid coverage")
        if energy:
            add(record, m, energy, sec)
    if (
        not months
        or any(not r for r in months.values())
        or len(seen) != len(months) * len(METRICS)
    ):
        raise ValueError("Expected five rows per month including missing values")
    return months, local


def plan(state, text, now, closed_only=False, defaults=None):
    """Allow one disjoint prefix before native accounting began. Never add overlapping totals."""
    prices = {}
    defaults = {r: rate(v) for r, v in (defaults or {}).items() if r in RATES}
    incoming, snap = decode(text, now, prices)
    result = deepcopy(state)
    first = datetime.fromisoformat(state["since"]).astimezone(now.tzinfo)
    changes = []
    for k, row in incoming.items():
        if closed_only and k == key(snap):
            continue
        saved = state.get("prices", {}).get(k, {})
        supplied = prices.get(k, {})
        if any(saved[r] != v for r, v in supplied.items() if r in saved):
            raise ValueError(f"Conflicting monthly prices: {k}")
        identical = state["months"].get(k) == row
        if identical and k not in state["closed"]:
            continue
        merged = defaults | supplied | saved
        if identical:
            if merged != saved:
                result.setdefault("prices", {})[k] = merged
                changes.append(k)
            continue
        end = min(snap.timestamp(), following(start(k, now.tzinfo)).timestamp())
        if k in state["closed"] or k in state["imported"] or end > first.timestamp():
            raise ValueError(f"Overlap or existing history: {k}")
        dest = result["months"].setdefault(k, {})
        for m, v in row.items():
            add(dest, m, v["energy"], v["seconds"])
        if merged:
            if k == key(now):
                merged.update(result.setdefault("rates", {}))
                result["rates"] = dict(merged)
            result.setdefault("prices", {})[k] = merged
        result["imported"].append(k)
        if k < key(now):
            result["closed"].append(k)
        changes.append(k)
    return result, sorted(changes)
