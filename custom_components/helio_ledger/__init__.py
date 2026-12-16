"""HelioLedger runtime. A separate store, device and timer per installation."""

import asyncio
import json
import math
import os
from copy import deepcopy
from datetime import UTC, datetime, timedelta
from pathlib import Path
from tempfile import NamedTemporaryFile

from homeassistant.const import EVENT_HOMEASSISTANT_STOP, Platform
from homeassistant.core import callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.event import (
    async_track_state_change_event,
    async_track_time_interval,
)
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .archive import encode, plan
from .delivery import deliver
from .model import (
    METRICS,
    accumulate,
    aggregate,
    balance,
    diagnostics,
    duration,
    following,
    key,
    start,
)
from .pricing import money, rate, summary
from .reconcile import reconcile
from .report import demo, render

DOMAIN = "helio_ledger"
PLATFORMS = (Platform.SENSOR, Platform.BUTTON, Platform.NUMBER)
POWER = {"W": 1, "kW": 1000, "MW": 1000000}
ENERGY = {"Wh": 0.001, "kWh": 1, "MWh": 1000}


def write_file(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(
        "w", encoding="utf-8", dir=path.parent, delete=False, newline=""
    ) as f:
        f.write(text)
    os.replace(f.name, path)


class Ledger:
    def __init__(self, hass, entry):
        self.hass = hass
        self.entry = entry
        self.config = entry.data
        self.signal = f"{DOMAIN}_{entry.entry_id}"
        self.store = Store(hass, 1, self.signal)
        self.folder = Path(hass.config.path(DOMAIN, entry.entry_id))
        self.previous = None
        self.next_pv_check = 0
        self.lock = asyncio.Lock()
        self.stops = []
        self.active = True

    async def setup(self):
        now = dt_util.now()
        self.state = await self.store.async_load() or {
            "since": now.isoformat(),
            "months": {},
            "closed": [],
            "imported": [],
        }
        self.state.setdefault("hours", {})
        self.state.setdefault("days", {})
        self.state.setdefault("prices", {})
        self.state.setdefault("rates", {})
        self.state.setdefault("meters", {})
        # Retire removed sources so re-adding them never counts the intervening period.
        for m, group in self.state["meters"].items():
            active = self.config.get(m + "_energy", [])
            self.state["meters"][m] = {
                eid: b
                for eid, b in group.items()
                if eid in (active if isinstance(active, list) else [active])
            }
        ids = {"sun.sun"}
        for k, v in self.config.items():
            if k.endswith(("_power", "_energy")):
                ids.update(v if isinstance(v, list) else [v])
        self.sample()
        self.stops = [
            async_track_state_change_event(self.hass, ids, self.sample),
            async_track_time_interval(self.hass, self.sample, timedelta(seconds=30)),
            async_track_time_interval(self.hass, self.tick, timedelta(minutes=1)),
            self.hass.bus.async_listen_once(EVENT_HOMEASSISTANT_STOP, self.shutdown),
        ]
        await self.save()

    def read(self, sources, units, solar=False):
        result = 0.0
        for entity in sources if isinstance(sources, list) else [sources]:
            state = self.hass.states.get(entity)
            if state is None or state.state in ("unknown", "unavailable"):
                if solar and self.hass.states.is_state("sun.sun", "below_horizon"):
                    continue
                return None
            try:
                value = (
                    float(state.state) * units[state.attributes["unit_of_measurement"]]
                )
            except (ValueError, KeyError):
                return None
            if not math.isfinite(value) or (
                value < 0
                and (units is ENERGY or (not solar and isinstance(sources, list)))
            ):
                return None
            result += max(0.0, value) if solar else value
        return result

    @callback
    def sample(self, event=None):
        if not self.active:
            return
        cfg = self.config
        now = dt_util.now()
        grid = self.read(cfg["grid_power"], POWER) if cfg.get("grid_power") else None
        if grid is not None and cfg["grid_export_positive"]:
            grid = -grid
        self.power = balance(
            self.read(cfg["consumption_power"], POWER),
            self.read(cfg["production_power"], POWER, True),
            grid,
            bool(cfg.get("grid_power")),
        )
        counters = {
            m: {
                eid: self.read(eid, ENERGY)
                for eid in (sources if isinstance(sources, list) else [sources])
            }
            for m in METRICS
            if (sources := cfg.get(m + "_energy"))
        }
        self.state["prices"].setdefault(key(now), dict(self.state["rates"]))
        current = (now, self.power, counters)
        accumulate(
            self.state["months"],
            self.previous,
            current,
            bool(cfg.get("grid_power")),
            self.state["hours"],
            self.state["days"],
            self.state["meters"],
            self.hass.states.is_state("sun.sun", "below_horizon")
            and self.power["production"] == 0,
        )
        today = now.date().isoformat()
        self.state["days"] = {today: self.state["days"].get(today, {})}
        self.previous = current
        self.publish(now)

    @callback
    def publish(self, now):
        months = self.state["months"]
        k = key(now)
        prev = key(start(k, now.tzinfo) - timedelta(days=1))
        self.periods = {
            "this_month": (months.get(k, {}), duration(k, now)),
            "last_month": (months.get(prev, {}), duration(prev, now)),
            "this_year": (
                aggregate(v for j, v in months.items() if j[:4] == k[:4] and j <= k),
                now.timestamp() - start(k[:4] + "-01", now.tzinfo).timestamp(),
            ),
        }
        self.periods["today"] = (
            self.state["days"].get(now.date().isoformat(), {}),
            now.timestamp()
            - now.replace(hour=0, minute=0, second=0, microsecond=0).timestamp(),
        )
        prices = self.state["prices"]
        _, ytd = summary(months, prices, k)
        self.costs = {
            "this_month": money(months.get(k, {}), prices.get(k, {})),
            "last_month": money(months.get(prev, {}), prices.get(prev, {})),
            "this_year": ytd,
        }
        self.check = diagnostics(*self.periods["this_month"])
        async_dispatcher_send(self.hass, self.signal)

    async def set_rate(self, field, value):
        async with self.lock:
            now = dt_util.now()
            self.state["rates"][field] = rate(value)
            self.state["prices"][key(now)] = dict(self.state["rates"])
            self.publish(now)
            await self.save()

    async def save(self):
        await self.store.async_save(deepcopy(self.state))

    async def export(self, selected=None):
        now = dt_util.now()
        months = {
            k: v
            for k, v in self.state["months"].items()
            if not selected or (k[:4] == selected and k in self.state["closed"])
        }
        if not months:
            raise HomeAssistantError("No energy recorded")
        path = self.folder / f"helio-ledger-{selected or 'snapshot'}.csv"
        await self.hass.async_add_executor_job(
            write_file, path, encode(months, now, self.state["prices"])
        )

    async def apply(self, text, closed_only, defaults=None, expected=None):
        async with self.lock:
            if not self.active:
                raise HomeAssistantError("Reloaded")
            now = dt_util.now()
            updated, changes = plan(self.state, text, now, closed_only, defaults)
            if expected is not None and expected != {
                k: updated.get("prices", {}).get(k, {}) for k in changes
            }:
                raise ValueError("Import preview changed")
            if changes:
                self.state = updated
                self.publish(now)
                await self.save()
                for y in {k[:4] for k in changes if k in updated["closed"]}:
                    await self.export(y)
                for k in changes:
                    if k in updated["closed"]:
                        await self.print_copy(k)
            return changes

    async def send(self, k=None, test=False):
        if not (
            self.config.get("notification_target") or self.config.get("email_targets")
        ):
            raise HomeAssistantError("Configure notifications first")
        now = dt_util.now()
        lang = self.hass.config.language
        if test:
            report = demo(self.entry.title, now, lang, self.state["rates"])
        else:
            if not self.state["closed"]:
                raise HomeAssistantError("No closed months")
            report = render(
                self.entry.title,
                k or max(self.state["closed"]),
                self.state["months"],
                now,
                lang,
                prices=self.state["prices"],
            )
        errors = await deliver(self.hass, self.config, report, self.entry.entry_id)
        if errors:
            raise HomeAssistantError("Delivery failed: " + ", ".join(errors))

    async def archive_hours(self, now):
        # UTC avoids ambiguous local times when daylight saving ends.
        pending = self.state["hours"]
        for hour in list(pending):
            if int(hour) >= int(now.timestamp() // 3600):
                continue
            stamp = datetime.fromtimestamp(int(hour) * 3600, UTC)
            target = (
                self.folder
                / "hourly"
                / stamp.strftime("%Y-%m")
                / stamp.strftime("%dT%HZ.json")
            )
            await self.hass.async_add_executor_job(
                write_file, target, json.dumps(pending[hour])
            )
            del pending[hour]

    async def print_copy(self, k):
        report = render(
            self.entry.title,
            k,
            self.state["months"],
            dt_util.now(),
            self.hass.config.language,
            prices=self.state["prices"],
        )
        await self.hass.async_add_executor_job(
            write_file, self.folder / f"helio-ledger-{k}.html", report["html"]
        )

    async def tick(self, event=None):
        async with self.lock:
            if not self.active:
                return
            now = dt_util.now()
            self.sample()
            await reconcile(self, now, ENERGY)
            for k in sorted(self.state["months"]):
                due = following(start(k, now.tzinfo)).replace(
                    hour=self.config["report_hour"]
                )
                if k in self.state["closed"] or now < due:
                    continue
                self.state["closed"].append(k)
                try:
                    await self.export(k[:4])
                    await self.print_copy(k)
                    await self.save()
                except Exception:
                    self.state["closed"].remove(k)
                    raise
                if self.config.get("notification_target") or self.config.get(
                    "email_targets"
                ):
                    try:
                        await self.send(k)
                    except HomeAssistantError:
                        # Persistent fallback already created. No automatic duplicate on reboot.
                        continue
            await self.archive_hours(now)
            await self.save()
            self.publish(now)

    async def shutdown(self, event=None):
        self.active = False
        for stop in self.stops:
            stop()
        self.stops = []
        async with self.lock:
            await self.save()


async def async_setup_entry(hass, entry):
    data = entry.runtime_data = Ledger(hass, entry)
    await data.setup()
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass, entry):
    if not await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        return False
    await entry.runtime_data.shutdown()
    return True
