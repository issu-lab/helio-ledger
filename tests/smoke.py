"""Isolated HA, fake electrical sources and in-memory notification transports."""

import asyncio
import shutil
import tempfile
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch

from homeassistant import bootstrap, loader
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util


async def run(temp):
    hass = HomeAssistant(temp)
    loader.async_setup(hass)
    hass.config.skip_pip = True
    await bootstrap.async_from_config_dict(
        {
            "homeassistant": {
                "latitude": 45.0,
                "longitude": 9.0,
                "elevation": 10,
                "unit_system": "metric",
                "currency": "EUR",
                "country": "IT",
                "name": "Lab",
                "time_zone": "Europe/Rome",
            },
            "sun": {},
        },
        hass,
    )
    await hass.async_start()
    try:
        calls = []

        async def collect(call):
            calls.append((call.domain, call.data))

        for domain in ("notify", "smtp"):
            hass.services.async_register(domain, "send_message", collect)
        targets = []
        for i in range(2):
            eid = (
                er.async_get(hass)
                .async_get_or_create(
                    "notify", "smtp", str(i), suggested_object_id=f"mail{i}"
                )
                .entity_id
            )
            hass.states.async_set(eid, "unknown")
            targets.append(eid)
        hass.states.async_set("notify.phone", "unknown")
        for entity, x, u in (("a", 100, "W"), ("b", 0.2, "kW"), ("pv", 500, "W")):
            hass.states.async_set("sensor." + entity, x, {"unit_of_measurement": u})
        settings = dict(
            name="Roof",
            consumption_power=["sensor.a", "sensor.b"],
            production_power=["sensor.pv"],
            notification_target="notify.phone",
            email_targets=targets,
            send_test=True,
        )
        f = await hass.config_entries.flow.async_init(
            "helio_ledger", context={"source": "user"}
        )
        result = await hass.config_entries.flow.async_configure(f["flow_id"], settings)
        assert result["type"] == "create_entry", result
        await asyncio.wait_for(hass.async_block_till_done(), 8)
        entry = result["result"]
        data = entry.runtime_data
        assert [x[0] for x in calls] == ["notify", "smtp"], calls
        assert (
            "html" not in calls[0][1]
            and "html" in calls[1][1]
            and "[TEST]" in calls[1][1]["title"]
        )
        assert calls[1][1]["entity_id"] == targets
        sensors = [
            x for x in hass.states.async_all("sensor") if "helio_ledger" in x.entity_id
        ]
        assert len(sensors) == 25, len(sensors)
        assert (
            float(hass.states.get("sensor.helio_ledger_roof_grid_power").state) == -200
        )
        from custom_components.helio_ledger.archive import encode
        from custom_components.helio_ledger.model import METRICS, duration, key, start

        now = dt_util.now()
        prev = key(start(key(now), now.tzinfo) - timedelta(days=2))
        older = key(start(prev, now.tzinfo) - timedelta(days=2))

        def row(k):
            return {
                m: {"energy": {"power": v}, "seconds": duration(k, now)}
                for m, v in zip(METRICS, [100, 80, 40, 60, 40])
            }

        csv = encode({older: row(older)}, now)
        options = hass.config_entries.options
        f = await options.async_init(entry.entry_id)
        from homeassistant.components.file_upload import FileUploadData

        file_id = "a" * 32
        upload = FileUploadData(Path(temp), {file_id: "sample.csv"})
        hass.data["file_upload"] = upload
        await hass.async_add_executor_job(upload.file_dir(file_id).mkdir)
        await hass.async_add_executor_job(upload.file_path(file_id).write_text, csv)
        f = await options.async_configure(
            f["flow_id"], {"file": file_id, "closed_only": True}
        )
        assert not upload.files
        assert f["step_id"] == "confirm", f
        f = await options.async_configure(f["flow_id"], {"confirm": True})
        assert len(calls) == 2 and older in data.state["closed"]
        data.state["months"][prev] = row(prev)
        with patch(
            "custom_components.helio_ledger.dt_util.now",
            return_value=now.replace(day=2) if now.day < 2 else now,
        ):
            await data.tick()
            await data.tick()
        assert (data.folder / f"helio-ledger-{prev}.html").exists()
        assert len(calls) == 4 and "TEST" not in calls[-1][1]["title"]
        from unittest.mock import AsyncMock, Mock

        from homeassistant.components.smtp.notify import MailNotifyEntity

        mail = Mock()
        mail._send_email = AsyncMock()
        await MailNotifyEntity.smtp_send_message(
            mail, **{k: v for k, v in calls[-1][1].items() if k != "entity_id"}
        )
        msg = mail._send_email.await_args.args[0]
        assert [x.get_content_type() for x in msg.iter_parts()] == [
            "text/plain",
            "text/html",
        ]
        assert msg.get_body(("plain",)).get_content().strip() == calls[-2][1]["message"]
        assert msg.get_body(("html",)).get_content().strip() == calls[-1][1]["html"]
        print("PASS HA upload and SMTP multipart/alternative without network delivery")
        for code in ("export", "resend", "test"):
            await hass.services.async_call(
                "button",
                "press",
                {"entity_id": "button.helio_ledger_roof_" + code},
                blocking=True,
            )
        assert len(calls) == 8
        assert (data.folder / "helio-ledger-snapshot.csv").exists()
        hass.states.async_set("notify.phone", "unavailable")
        from custom_components.helio_ledger.delivery import deliver
        from custom_components.helio_ledger.report import demo

        assert await deliver(hass, settings, demo("Roof", now, "it"), "lab") == [
            "notify"
        ]
        assert len(calls) == 9 and calls[-1][0] == "smtp"
        hass.states.async_set("notify.phone", "unknown")
        hass.states.async_set(targets[0], "unavailable")
        assert await deliver(hass, settings, demo("Roof", now, "it"), "lab") == ["smtp"]
        assert calls[-1][0] == "notify"
        f = await hass.config_entries.flow.async_init(
            "helio_ledger",
            context={"source": "reconfigure", "entry_id": entry.entry_id},
        )
        r = await hass.config_entries.flow.async_configure(
            f["flow_id"], {**settings, "send_test": False, "email_targets": []}
        )
        assert r["reason"] == "reconfigure_successful", r
        await asyncio.wait_for(hass.async_block_till_done(), 8)
        assert prev in entry.runtime_data.state["closed"]
        await hass.config_entries.async_unload(entry.entry_id)
        print(
            "PASS HA: 25 sensors, two channels, test, failure isolation, import, close, idempotency, buttons and reload"
        )
    except BaseException:
        import traceback

        traceback.print_exc()
        raise
    finally:
        await hass.async_stop(force=True)


with tempfile.TemporaryDirectory() as d:
    shutil.copytree(
        Path(__file__).resolve().parents[1] / "custom_components",
        Path(d) / "custom_components",
    )
    asyncio.run(run(d))
