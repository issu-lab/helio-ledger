"""Independent per-installation tariffs, deliberately unset until configured."""

from homeassistant.components.number import NumberEntity, NumberMode

from .pricing import RATES
from .sensor import Base


class Tariff(Base, NumberEntity):
    _attr_native_min_value = 0
    _attr_native_max_value = 100
    _attr_native_step = 0.000001
    _attr_native_unit_of_measurement = "€/kWh"
    _attr_mode = NumberMode.BOX
    _attr_icon = "mdi:currency-eur"

    @property
    def native_value(self):
        return self.data.state["rates"].get(self.translation_key)

    async def async_set_native_value(self, value):
        await self.data.set_rate(self.translation_key, value)


async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities([Tariff(entry, k, "number") for k in RATES])
