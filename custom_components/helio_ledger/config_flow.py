"""Source selection, notification tests and previewed CSV uploads."""

import csv
from pathlib import Path

import voluptuous as vol
from homeassistant import config_entries
from homeassistant.components.file_upload import process_uploaded_file
from homeassistant.core import callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import selector as s
from homeassistant.util import dt as dt_util
from homeassistant.util import slugify

from . import DOMAIN, ENERGY, POWER
from .archive import plan
from .delivery import deliver
from .pricing import RATES
from .report import demo


def entity(multiple=False, domain="sensor", **kwargs):
    return s.EntitySelector(
        s.EntitySelectorConfig(domain=domain, multiple=multiple, **kwargs)
    )


GROUPS = {
    "sensors": (
        "consumption_power",
        "production_power",
        "consumption_energy",
        "production_energy",
    ),
    "grid": (
        "grid_power",
        "grid_export_positive",
        "grid_import_energy",
        "grid_export_energy",
    ),
    "notifications": (
        "notification_target",
        "email_targets",
        "report_hour",
        "send_test",
    ),
}


def notify_selector(hass, current):
    ids = set(hass.states.async_entity_ids("notify"))
    ids.update(
        e.entity_id
        for e in er.async_get(hass).entities.values()
        if e.domain == "notify" and not e.disabled
    )
    options = [{"label": eid, "value": eid} for eid in sorted(ids)]
    for service in sorted(hass.services.async_services_for_domain("notify")):
        if service != "send_message":
            options.append(
                {"label": f"notify.{service} ⚡", "value": "action:notify." + service}
            )
    if current and all(o["value"] != current for o in options):
        options.append({"label": current, "value": current})
    return s.SelectSelector(
        s.SelectSelectorConfig(options=options, mode=s.SelectSelectorMode.DROPDOWN)
    )


def fields(hass, current=None):
    return vol.Schema(
        {
            vol.Required("name"): str,
            vol.Required("consumption_power"): entity(True),
            vol.Required("production_power"): entity(True),
            vol.Optional("consumption_energy"): entity(True),
            vol.Optional("production_energy"): entity(True),
            vol.Optional("grid_power"): entity(),
            vol.Required("grid_export_positive", default=False): bool,
            vol.Optional("grid_import_energy"): entity(),
            vol.Optional("grid_export_energy"): entity(),
            vol.Optional("notification_target"): notify_selector(hass, current),
            vol.Optional("email_targets", default=[]): entity(
                True, "notify", integration="smtp"
            ),
            vol.Required("report_hour", default=9): s.NumberSelector(
                s.NumberSelectorConfig(
                    min=0, max=23, step=1, mode=s.NumberSelectorMode.BOX
                )
            ),
            vol.Required("send_test", default=False): bool,
        }
    )


def validate(hass, data, group=None):
    if (
        not slugify(data["name"])
        or any(ord(x) < 32 for x in data["name"])
        or len(data["name"]) > 64
    ):
        return "name"
    if not data["consumption_power"] or not data["production_power"]:
        return "sources"
    if bool(data.get("grid_import_energy")) != bool(data.get("grid_export_energy")) or (
        data.get("grid_import_energy") and not data.get("grid_power")
    ):
        return "grid"
    seen = set()
    for k, v in data.items():
        if not k.endswith(("_power", "_energy", "_target", "_targets")):
            continue
        for eid in v if isinstance(v, list) else [v]:
            if eid in seen:
                return "sources"
            seen.add(eid)
            if group and k not in GROUPS[group]:
                continue
            if k == "notification_target" and eid.startswith("action:notify."):
                service = eid.removeprefix("action:notify.")
                if service == "send_message" or not hass.services.has_service(
                    "notify", service
                ):
                    return "targets"
                continue
            item = er.async_get(hass).async_get(eid)
            state = hass.states.get(eid)
            if (not item and not state) or (item and item.platform == DOMAIN):
                return "sources"
            if k.endswith(("_target", "_targets")):
                if not eid.startswith("notify.") or (
                    k == "email_targets" and (not item or item.platform != "smtp")
                ):
                    return "targets"
            else:
                units = POWER if k.endswith("_power") else ENERGY
                if not eid.startswith("sensor.") or (
                    state
                    and state.state not in ("unknown", "unavailable")
                    and state.attributes.get("unit_of_measurement") not in units
                ):
                    return "sources"
    if data["send_test"] and not (
        data.get("notification_target") or data.get("email_targets")
    ):
        return "targets"


class Flow(config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 1

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        return OptionsFlow()

    async def async_step_user(self, user_input=None):
        return await self.form("user", user_input)

    async def async_step_reconfigure(self, user_input=None):
        return await self.form("reconfigure", user_input, self._get_reconfigure_entry())

    async def form(self, step, data, entry=None):
        errors = {}
        if data is not None:
            err = validate(self.hass, data)
            if not err and any(
                e != entry and slugify(e.title) == slugify(data["name"])
                for e in self._async_current_entries()
            ):
                err = "duplicate"
            if not err and data["send_test"]:
                errors_found = await deliver(
                    self.hass,
                    data,
                    demo(data["name"], dt_util.now(), self.hass.config.language),
                    "setup",
                )
                if errors_found:
                    err = "test"
            if not err:
                values = {k: v for k, v in data.items() if k != "send_test"}
                values["report_hour"] = int(values["report_hour"])
                if entry:
                    return self.async_update_reload_and_abort(
                        entry, title=data["name"], data=values
                    )
                return self.async_create_entry(title=data["name"], data=values)
            errors["base"] = err
        defaults = dict(data or (entry.data if entry else {}))
        defaults["send_test"] = False
        return self.async_show_form(
            step_id=step,
            data_schema=self.add_suggested_values_to_schema(
                fields(self.hass, defaults.get("notification_target")), defaults
            ),
            errors=errors,
        )


def read_upload(hass, file_id):
    with process_uploaded_file(hass, file_id) as path:
        if Path(path).stat().st_size > 2000000:
            raise ValueError("File too large")
        return Path(path).read_text(encoding="utf-8-sig")


class OptionsFlow(config_entries.OptionsFlow):
    async def async_step_init(self, user_input=None):
        return self.async_show_menu(step_id="init", menu_options=[*GROUPS, "history"])

    async def async_step_sensors(self, user_input=None):
        return await self.edit("sensors", user_input)

    async def async_step_grid(self, user_input=None):
        return await self.edit("grid", user_input)

    async def async_step_notifications(self, user_input=None):
        return await self.edit("notifications", user_input)

    async def edit(self, group, user_input):
        entry = self.config_entry
        keys = GROUPS[group]
        errors = {}
        if user_input is not None:
            values = {k: v for k, v in entry.data.items() if k not in keys}
            values.update({k: v for k, v in user_input.items() if k in keys})
            values.setdefault("send_test", False)
            err = validate(self.hass, values, group)
            if not err and values["send_test"]:
                report = demo(
                    entry.title,
                    dt_util.now(),
                    self.hass.config.language,
                    entry.runtime_data.state["rates"],
                )
                if await deliver(self.hass, values, report, entry.entry_id):
                    err = "test"
            if not err:
                values.pop("send_test")
                values["report_hour"] = int(values["report_hour"])
                if self.hass.config_entries.async_update_entry(entry, data=values):
                    await self.hass.config_entries.async_reload(entry.entry_id)
                return self.async_create_entry(title="", data=dict(entry.options))
            errors["base"] = err
        defaults = dict(entry.data if user_input is None else user_input)
        defaults["send_test"] = False
        schema = vol.Schema(
            {
                k: v
                for k, v in fields(
                    self.hass, defaults.get("notification_target")
                ).schema.items()
                if str(k) in keys
            }
        )
        return self.async_show_form(
            step_id=group,
            data_schema=self.add_suggested_values_to_schema(schema, defaults),
            errors=errors,
        )

    async def async_step_history(self, user_input=None):
        errors = {}
        if user_input:
            try:
                self.text = await self.hass.async_add_executor_job(
                    read_upload, self.hass, user_input["file"]
                )
                self.closed = user_input["closed_only"]
                self.defaults = {
                    r: user_input[r] for r in RATES if user_input.get(r) is not None
                }
                preview, self.changes = plan(
                    self.config_entry.runtime_data.state,
                    self.text,
                    dt_util.now(),
                    self.closed,
                    self.defaults,
                )
                self.expected = {k: preview["prices"].get(k, {}) for k in self.changes}
                self.filled = sum(
                    k in self.config_entry.runtime_data.state["closed"]
                    for k in self.changes
                )
            except (OSError, ValueError, OverflowError, csv.Error, KeyError):
                errors["base"] = "invalid"
            else:
                if not self.changes:
                    return self.async_abort(reason="unchanged")
                return await self.async_step_confirm()
        return self.async_show_form(
            step_id="history",
            data_schema=vol.Schema(
                {
                    vol.Required("file"): s.FileSelector(
                        s.FileSelectorConfig(accept=".csv")
                    ),
                    vol.Required("closed_only", default=True): bool,
                    **{
                        vol.Optional(r): s.NumberSelector(
                            s.NumberSelectorConfig(
                                min=0,
                                max=100,
                                step="any",
                                mode=s.NumberSelectorMode.BOX,
                                unit_of_measurement="€/kWh",
                            )
                        )
                        for r in RATES
                    },
                }
            ),
            errors=errors,
        )

    async def async_step_confirm(self, user_input=None):
        if user_input is not None:
            if not user_input["confirm"]:
                return self.async_abort(reason="cancelled")
            try:
                await self.config_entry.runtime_data.apply(
                    self.text, self.closed, self.defaults, self.expected
                )
            except ValueError:
                return self.async_abort(reason="changed")
            return self.async_create_entry(title="", data={})
        return self.async_show_form(
            step_id="confirm",
            data_schema=vol.Schema({vol.Required("confirm", default=False): bool}),
            description_placeholders={
                "name": self.config_entry.title,
                "months": ", ".join(self.changes),
                "filled": str(self.filled),
                "purchase": str(self.defaults.get("purchase_price", "—")),
                "sale": str(self.defaults.get("export_price", "—")),
            },
        )
