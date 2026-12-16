from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity import Entity
from homeassistant.util import slugify

from . import DOMAIN
from .model import METRICS, PERIODS, coverage, total
from .pricing import COSTS


class Base(Entity):
    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, entry, code, domain):
        self.data = entry.runtime_data
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name=entry.title,
            manufacturer="iSSU Lab",
            model="HelioLedger",
        )
        self._attr_unique_id = f"{entry.entry_id}_{code}"
        self.entity_id = f"{domain}.{DOMAIN}_{slugify(entry.title)}_{code}"
        self._attr_translation_key = code

    async def async_added_to_hass(self):
        self.async_on_remove(
            async_dispatcher_connect(
                self.hass, self.data.signal, self.async_write_ha_state
            )
        )


class Reading(Base, SensorEntity):
    def __init__(self, entry, metric, period=None):
        self.metric = metric
        self.period = period
        super().__init__(entry, metric + "_" + (period or "power"), "sensor")
        if period:
            self._attr_native_unit_of_measurement = "kWh"
            self._attr_device_class = SensorDeviceClass.ENERGY
        else:
            self._attr_native_unit_of_measurement = "W"
            self._attr_device_class = SensorDeviceClass.POWER
            self._attr_state_class = SensorStateClass.MEASUREMENT

    @property
    def native_value(self):
        v = (
            total(self.data.periods[self.period][0], self.metric)
            if self.period
            else self.data.power[self.metric]
        )
        return round(v, 4) if v is not None else None

    @property
    def available(self):
        return self.native_value is not None

    @property
    def extra_state_attributes(self):
        if self.period:
            row, span = self.data.periods[self.period]
            cov = coverage(row, self.metric, span)
            return {
                "coverage_percent": round(cov, 3) if cov is not None else None,
                "origin_kwh": {
                    k: round(v, 5)
                    for k, v in row.get(self.metric, {}).get("energy", {}).items()
                },
            }
        return {
            "grid_source": "measured"
            if self.data.config.get("grid_power")
            else "estimated"
        }


class Cost(Base, SensorEntity):
    _attr_native_unit_of_measurement = "EUR"
    _attr_device_class = SensorDeviceClass.MONETARY

    def __init__(self, entry, metric, period):
        self.metric = metric
        self.period = period
        super().__init__(entry, metric + "_" + period, "sensor")

    @property
    def native_value(self):
        return self.data.costs[self.period][self.metric]


class Check(Base, SensorEntity):
    @property
    def native_value(self):
        return self.data.check[self.translation_key]

    @property
    def native_unit_of_measurement(self):
        return "%" if self.translation_key.endswith("percent") else "kWh"


async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities(
        [
            *(Reading(entry, m) for m in (*METRICS, "grid")),
            *(Reading(entry, m, p) for m in METRICS for p in PERIODS),
            *(Reading(entry, m, "today") for m in METRICS),
            *(Cost(entry, m, p) for m in COSTS for p in PERIODS),
            *(Check(entry, m, "sensor") for m in entry.runtime_data.check),
        ]
    )
