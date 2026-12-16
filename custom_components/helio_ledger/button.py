from homeassistant.components.button import ButtonEntity

from .sensor import Base


class Action(Base, ButtonEntity):
    @property
    def available(self):
        if self.translation_key == "export":
            return bool(self.data.state["months"])
        if self.translation_key == "resend" and not self.data.state["closed"]:
            return False
        return bool(
            self.data.config.get("notification_target")
            or self.data.config.get("email_targets")
        )

    async def async_press(self):
        if self.translation_key == "export":
            await self.data.export()
        else:
            await self.data.send(test=self.translation_key == "test")


async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities(
        [Action(entry, k, "button") for k in ("export", "resend", "test")]
    )
