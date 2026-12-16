"""Reconcile a historical PV prefix ending on an hourly Recorder boundary."""

import logging
from datetime import UTC, datetime, timedelta
from math import isclose, isfinite

from .model import key, start

_LOGGER = logging.getLogger(__name__)


def candidate(state, sources, now):
    if len(sources) != 1 or "pv_bridge" in state:
        return None
    since = datetime.fromisoformat(state["since"]).astimezone(now.tzinfo)
    month = key(since)
    if month != key(now) or month not in state["imported"] or month in state["closed"]:
        return None
    energy = state["months"][month].get("production", {}).get("energy", {})
    meters = state["meters"].get("production", {})
    if (
        "historical" not in energy
        or set(meters) != set(sources)
        or set(energy) - {"historical", "meter", "reconstructed", "estimated"}
        or energy.get("estimated", 0)
    ):
        return None
    return since


def evidence(hass, source, since, units):
    """Read only the initial counter and the relevant hourly energy statistics."""
    from homeassistant.components.recorder.history import get_significant_states
    from homeassistant.components.recorder.statistics import statistics_during_period

    instant = since.astimezone(UTC)
    samples = get_significant_states(
        hass,
        instant,
        instant + timedelta(seconds=1),
        [source],
        include_start_time_state=True,
    ).get(source, [])
    if not samples or samples[0].last_updated > instant:
        return None
    initial = samples[0]
    unit = initial.attributes.get("unit_of_measurement")
    if unit not in units or initial.state in ("unknown", "unavailable"):
        return None
    first = start(key(since), since.tzinfo).astimezone(UTC)
    rows = statistics_during_period(
        hass,
        first - timedelta(days=2),
        instant + timedelta(hours=1),
        {source},
        "hour",
        {"energy": "kWh"},
        {"state", "sum"},
    )
    return float(initial.state) * units[unit], rows.get(source, [])


def bridge(state, source, since, initial, rows):
    """Only add a positive gap independently confirmed by the same lifetime meter."""
    month = key(since)
    first = start(month, since.tzinfo).timestamp()
    hour = since.astimezone(UTC).replace(minute=0, second=0, microsecond=0).timestamp()
    base = max(
        (r for r in rows if r["start"] <= first), key=lambda r: r["start"], default=None
    )
    before = next((r for r in rows if r["start"] == hour - 3600), None)
    after = next((r for r in rows if r["start"] == hour), None)
    if not base or not before or not after or before["start"] <= base["start"]:
        return
    if any(
        r.get(f) is None or not isfinite(r[f])
        for r in (base, before, after)
        for f in ("state", "sum")
    ):
        return
    energy = state["months"][month]["production"]["energy"]
    last = state["meters"]["production"][source][1]
    native = energy.get("meter", 0) + energy.get("reconstructed", 0)
    gap = round(initial - before["state"], 9)
    if (
        "pv_bridge" in state
        or month in state["closed"]
        or not 0 < gap
        or not initial <= after["state"] <= last + 1e-6
        or not isclose(last - native, initial, abs_tol=1e-6, rel_tol=0)
        or not isclose(
            before["sum"] - base["sum"],
            energy["historical"],
            abs_tol=0.000051,
            rel_tol=0,
        )
        or any(
            not isclose(
                r["state"] - base["state"],
                r["sum"] - base["sum"],
                abs_tol=1e-6,
                rel_tol=0,
            )
            for r in (before, after)
        )
    ):
        return
    energy["reconstructed"] = energy.get("reconstructed", 0) + gap
    state["pv_bridge"] = {
        "month": month,
        "kwh": gap,
        "source": source,
        "boundary": hour,
    }
    _LOGGER.info(
        "Recovered %.6f kWh of solar production before native metering in %s",
        gap,
        month,
    )


async def reconcile(ledger, now, units):
    sources = ledger.config.get("production_energy", [])
    since = candidate(ledger.state, sources, now)
    if since is None or "recorder" not in ledger.hass.config.components:
        return
    if now.timestamp() < ledger.next_pv_check:
        return
    ledger.next_pv_check = now.timestamp() + 3600
    try:
        from homeassistant.components.recorder import get_instance

        result = await get_instance(ledger.hass).async_add_executor_job(
            evidence, ledger.hass, sources[0], since, units
        )
        if result and ledger.active and candidate(ledger.state, sources, now):
            bridge(ledger.state, sources[0], since, *result)
    except Exception:
        _LOGGER.warning(
            "Unable to verify imported solar production with Recorder", exc_info=True
        )
