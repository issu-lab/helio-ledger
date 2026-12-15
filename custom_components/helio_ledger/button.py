from homeassistant.components.button import ButtonEntity

from .sensor import Base


class Action(Base, ButtonEntity):
    async def async_press(self):
        if self.translation_key == "export":
            await self.data.export()
        else:
            await self.data.send(test=self.translation_key == "test")


async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities(
        [Action(entry, k, "button") for k in ("export", "resend", "test")]
    )
