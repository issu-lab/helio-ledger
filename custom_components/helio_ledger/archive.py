"""Portable CSV version 1. No HA or producer dependencies."""

import csv
import io
import math
from copy import deepcopy
from datetime import datetime

from .model import METRICS, ORIGINS, add, duration, following, key, start

HEADER = [
    "version",
    "month",
    "status",
    "snapshot_at",
    "metric",
    "covered_seconds",
    *ORIGINS,
]


def encode(months, now):
    buf = io.StringIO(newline="")
    writer = csv.writer(buf)
    writer.writerow(HEADER)
    for k, row in sorted(months.items()):
        if not row:
            continue
        for m in METRICS:
            v = row.get(m, {})
            writer.writerow(
                [
                    1,
                    k,
                    "open" if k == key(now) else "closed",
                    now.isoformat(),
                    m,
                    v.get("seconds"),
                    *(v.get("energy", {}).get(o) for o in ORIGINS),
                ]
            )
    return buf.getvalue()


def decode(text, now):
    if len(text) > 2_000_000:
        raise ValueError("CSV too large")
    rows = csv.reader(io.StringIO(text.lstrip("\ufeff")), strict=True)
    if next(rows, None) != HEADER:
        raise ValueError("Invalid HelioLedger CSV v1 header")
    seen = set()
    months = {}
    snapshot = None
    for idx, row in enumerate(rows, 2):
        if len(row) != len(HEADER):
            raise ValueError(f"Incorrect width at row {idx}")
        version, k, status, stamp, m, seconds, *values = row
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
            version != "1"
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
        if sec is not None and (not energy or not 0 < sec <= duration(k, local) + 0.01):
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


def plan(state, text, now, closed_only=False):
    """Allow one disjoint prefix before native accounting began. Never add overlapping totals."""
    incoming, snap = decode(text, now)
    result = deepcopy(state)
    first = datetime.fromisoformat(state["since"]).astimezone(now.tzinfo)
    changes = []
    for k, row in incoming.items():
        if closed_only and k == key(snap):
            continue
        if state["months"].get(k) == row:
            continue
        end = min(snap.timestamp(), following(start(k, now.tzinfo)).timestamp())
        if k in state["closed"] or k in state["imported"] or end > first.timestamp():
            raise ValueError(f"Overlap or existing history: {k}")
        dest = result["months"].setdefault(k, {})
        for m, v in row.items():
            add(dest, m, v["energy"], v["seconds"])
        result["imported"].append(k)
        if k < key(now):
            result["closed"].append(k)
        changes.append(k)
    return result, sorted(changes)
