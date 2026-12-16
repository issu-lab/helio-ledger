"""Interval accounting. Times are local aware datetimes, durations are elapsed seconds."""

from datetime import datetime, timedelta
from math import isfinite

METRICS = (
    "consumption",
    "production",
    "self_consumption",
    "grid_import",
    "grid_export",
)
ORIGINS = ("meter", "power", "estimated", "derived", "reconstructed", "historical")
PERIODS = ("this_month", "last_month", "this_year")


def key(t):
    return t.strftime("%Y-%m")


def start(k, tz):
    return datetime.strptime(k, "%Y-%m").replace(tzinfo=tz)


def following(t):
    return (t.replace(day=28) + timedelta(days=4)).replace(day=1)


def duration(k, now):
    t = start(k, now.tzinfo)
    return min(now.timestamp(), following(t).timestamp()) - t.timestamp()


def balance(house, pv, grid, measured):
    if pv is not None:
        pv = max(0.0, pv)
    if not measured:
        grid = None if None in (house, pv) else house - pv
    export = None if grid is None else max(0.0, -grid)
    return dict(
        consumption=house,
        production=pv,
        grid=grid,
        grid_import=None if grid is None else max(0.0, grid),
        grid_export=export,
        self_consumption=None if None in (pv, export) else max(0.0, pv - export),
    )


def add(record, metric, energy, seconds):
    dest = record.setdefault(metric, {"energy": {}, "seconds": 0.0})
    dest["seconds"] = (
        None
        if seconds is None or dest["seconds"] is None
        else dest["seconds"] + seconds
    )
    for origin, val in energy.items():
        dest["energy"][origin] = dest["energy"].get(origin, 0.0) + val


def meter_updates(baselines, readings, now, previous_time, dark):
    """Keep independent baselines. Missing sources never hide another meter's reset."""
    results = {}
    stamp = now.timestamp()
    for metric, group in readings.items():
        saved = baselines.setdefault(metric, {})
        energy = {}
        covered = True
        for source, value in group.items():
            prior = saved.get(source)
            if value is None:
                if metric == "production" and dark:
                    energy.setdefault("estimated", 0.0)
                else:
                    covered = False
                continue
            if prior and stamp < prior[0]:
                covered = False
                continue
            saved[source] = [stamp, value]
            if not prior or value < prior[1]:
                covered = False
                continue
            delta = value - prior[1]
            regular = previous_time == prior[0] and 0 < stamp - prior[0] <= 180
            if not regular:
                covered = False
            origin = "meter" if regular else "reconstructed"
            if regular or delta:
                energy[origin] = energy.get(origin, 0.0) + delta
        if energy:
            results[metric] = (energy, covered)
    return results


def distribute(months, hours, days, t, now, metric, energy, seconds):
    """Assign a recovered difference once at read time. Never rewrite a closed period."""
    elapsed = now.timestamp() - t.timestamp()
    segments = [
        (months, key(t), key(now), following(start(key(t), t.tzinfo)).timestamp())
    ]
    if hours is not None:
        hour = int(t.timestamp() // 3600)
        segments.append(
            (hours, str(hour), str(int(now.timestamp() // 3600)), (hour + 1) * 3600)
        )
    if days is not None:
        midnight = t.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(
            days=1
        )
        segments.append(
            (days, t.date().isoformat(), now.date().isoformat(), midnight.timestamp())
        )
    for store, left, right, boundary in segments:
        first = min(boundary - t.timestamp(), elapsed)
        for k, part in ((left, first), (right, elapsed - first)):
            if part > 0:
                add(
                    store.setdefault(k, {}),
                    metric,
                    {o: a * part / elapsed for o, a in energy.items()},
                    seconds * part / elapsed,
                )


def accumulate(
    months,
    previous,
    current,
    measured,
    hours=None,
    days=None,
    baselines=None,
    dark=False,
):
    now, power, counters = current
    t, p, old = previous if previous else (now, {}, {})
    elapsed = now.timestamp() - t.timestamp()
    if elapsed < 0:
        return
    if baselines is None:
        # Legacy single-counter callers without a persisted baseline.
        counters = {m: {m: v} for m, v in counters.items()}
        baselines = {
            m: {m: [t.timestamp(), v]} for m, v in old.items() if v is not None
        }
        dark = power.get("production") == 0 and p.get("production") == 0
    updates = meter_updates(
        baselines, counters, now, t.timestamp() if previous else None, dark
    )
    for metric, (energy, covered) in updates.items():
        recovered = energy.pop("reconstructed", 0)
        if recovered:
            for store, k in (
                (months, key(now)),
                (hours, str(int(now.timestamp() // 3600))),
                (days, now.date().isoformat()),
            ):
                if store is not None:
                    add(
                        store.setdefault(k, {}),
                        metric,
                        {"reconstructed": recovered},
                        0.0,
                    )
        if energy and 0 < elapsed <= 180:
            distribute(
                months, hours, days, t, now, metric, energy, elapsed if covered else 0.0
            )
    if not 0 < elapsed <= 180:
        return
    for metric in METRICS:
        if metric in counters or None in (p[metric], power[metric]):
            continue
        amount = p[metric] * elapsed / 3600000
        origin = (
            "power" if metric in METRICS[:2] else "derived" if measured else "estimated"
        )
        if isfinite(amount) and amount >= 0:
            distribute(months, hours, days, t, now, metric, {origin: amount}, elapsed)


def total(record, m):
    return sum(record[m]["energy"].values()) if m in record else None


def aggregate(rows):
    out = {}
    for row in rows:
        for metric, data in row.items():
            add(out, metric, data["energy"], data["seconds"])
    return out


def coverage(record, m, span):
    sec = record.get(m, {}).get("seconds")
    return min(100, 100 * sec / span) if sec is not None and span > 0 else None


def diagnostics(row, span):
    vals = [total(row, m) for m in METRICS]
    c, p, s, i, e = vals
    result = {}
    for label, a, b in (("consumption", c, i), ("production", p, e)):
        result[label + "_gap_kwh"] = None if None in (a, b, s) else round(a - b - s, 4)
    for label, denom, metric in (
        ("self_consumption", p, "production"),
        ("self_sufficiency", c, "consumption"),
    ):
        good = all(
            (coverage(row, m, span) or 0) >= 99.5 for m in (metric, "self_consumption")
        )
        result[label + "_percent"] = (
            round(s * 100 / denom, 2) if good and denom and s <= denom else None
        )
    return result
