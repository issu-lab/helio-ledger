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
        assert len(sensors) == 54, len(sensors)
        assert (
            float(hass.states.get("sensor.helio_ledger_roof_grid_power").state) == -200
        )
        from custom_components.helio_ledger.archive import encode
        from custom_components.helio_ledger.model import METRICS, duration, key, start

        for name, val in (("purchase_price", 0.24), ("export_price", 0.1)):
            eid = "number.helio_ledger_roof_" + name
            assert hass.states.get(eid).state == "unknown"
            await hass.services.async_call(
                "number", "set_value", {"entity_id": eid, "value": val}, blocking=True
            )
            assert float(hass.states.get(eid).state) == val
        resend = "button.helio_ledger_roof_resend"
        assert hass.states.is_state(resend, "unavailable")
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

        async def menu(step):
            flow = await options.async_init(entry.entry_id)
            assert flow["type"] == "menu"
            assert set(flow["menu_options"]) == {
                "sensors",
                "grid",
                "notifications",
                "history",
            }
            return await options.async_configure(
                flow["flow_id"], {"next_step_id": step}
            )

        f = await menu("history")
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
        f = await menu("history")
        upload.files[file_id] = "backfill.csv"
        await hass.async_add_executor_job(upload.file_dir(file_id).mkdir)
        await hass.async_add_executor_job(upload.file_path(file_id).write_text, csv)
        f = await options.async_configure(
            f["flow_id"],
            dict(
                file=file_id, closed_only=True, purchase_price=0.24, export_price=0.10
            ),
        )
        assert (
            f["step_id"] == "confirm" and f["description_placeholders"]["filled"] == "1"
        ), f
        await options.async_configure(f["flow_id"], {"confirm": True})
        assert data.state["prices"][older] == dict(
            purchase_price=0.24, export_price=0.1
        )
        assert data.state["months"][older] == row(older) and len(calls) == 2
        data.state["months"][prev] = row(prev)
        data.state["prices"][prev] = dict(data.state["rates"])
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
        assert msg.get_body(("plain",)).get_content().strip() == calls[-1][1]["message"]
        assert msg.get_body(("html",)).get_content().strip() == calls[-1][1]["html"]
        print("PASS HA upload and SMTP multipart/alternative without network delivery")
        assert not hass.states.is_state(resend, "unavailable")
        await data.set_rate("purchase_price", 0.31)
        for code in ("export", "resend", "test"):
            await hass.services.async_call(
                "button",
                "press",
                {"entity_id": "button.helio_ledger_roof_" + code},
                blocking=True,
            )
        assert len(calls) == 8
        assert calls[2:4] == calls[4:6]
        assert "[TEST]" in calls[-1][1]["title"]
        await data.set_rate("purchase_price", 0.24)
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
        assert entry.runtime_data.state["rates"] == {
            "purchase_price": 0.24,
            "export_price": 0.1,
        }
        await entry.runtime_data.set_rate("purchase_price", 0.33)
        assert entry.runtime_data.state["prices"][prev]["purchase_price"] == 0.24
        assert (
            float(hass.states.get("sensor.helio_ledger_roof_net_cost_last_month").state)
            == 10.4
        )

        # Two independent meters for each group. Reload while the inverter sleeps.
        def meter(name, value):
            hass.states.async_set(
                "sensor." + name, value, {"unit_of_measurement": "kWh"}
            )

        for device in ("east", "west", "up", "down"):
            meter(device, 100)
        flow = await hass.config_entries.flow.async_init(
            "helio_ledger",
            context={"source": "reconfigure", "entry_id": entry.entry_id},
        )
        changed = await hass.config_entries.flow.async_configure(
            flow["flow_id"],
            {
                **settings,
                "send_test": False,
                "email_targets": [],
                "production_energy": ["sensor.east", "sensor.west"],
                "consumption_energy": ["sensor.up", "sensor.down"],
            },
        )
        assert changed["reason"] == "reconfigure_successful"
        await hass.async_block_till_done()

        def reading(metric):
            return float(hass.states.get("sensor.helio_ledger_roof_" + metric).state)

        before = reading("production_this_month")
        loads = reading("consumption_this_month")
        meter("east", 101)
        meter("west", 102)
        meter("down", 104)
        meter("up", 105)
        await hass.async_block_till_done()
        assert abs(reading("production_this_month") - before - 3) < 0.001
        assert abs(reading("consumption_this_month") - loads - 9) < 0.001
        hass.states.async_set("sun.sun", "below_horizon")
        hass.states.async_set("sensor.pv", "unavailable")
        meter("east", "unavailable")
        meter("west", "unavailable")
        await hass.async_block_till_done()
        daily = reading("production_today")
        await hass.config_entries.async_reload(entry.entry_id)
        await hass.async_block_till_done()
        assert reading("production_power") == 0
        assert reading("production_today") == daily
        assert abs(reading("production_this_month") - before - 3) < 0.001
        meter("east", 101.5)
        meter("west", 102)
        await hass.async_block_till_done()
        assert abs(reading("production_this_month") - before - 3.5) < 0.001
        await hass.config_entries.async_reload(entry.entry_id)
        assert abs(reading("production_this_month") - before - 3.5) < 0.001

        async def edit(step, **values):
            form = await menu(step)
            assert form["step_id"] == step
            result = await options.async_configure(form["flow_id"], values)
            assert result["type"] == "create_entry", result
            await hass.async_block_till_done()

        hass.states.async_set("sensor.line", 350, {"unit_of_measurement": "W"})
        form = await menu("grid")
        for payload, reason in [
            ({"grid_power": "sensor.a"}, "sources"),
            ({"grid_power": "sensor.line", "grid_import_energy": "sensor.up"}, "grid"),
            ({"grid_power": "sensor.up"}, "sources"),
        ]:
            invalid = await options.async_configure(form["flow_id"], payload)
            assert invalid["errors"]["base"] == reason, invalid
            assert "grid_power" not in entry.data
        await options.async_configure(
            form["flow_id"],
            {"grid_power": "sensor.line", "grid_export_positive": False},
        )
        await hass.async_block_till_done()
        assert reading("grid_power") == 350
        await edit("grid", grid_power="sensor.line", grid_export_positive=True)
        assert reading("grid_power") == -350
        assert entry.data["notification_target"] == "notify.phone"
        await edit(
            "sensors", consumption_power=["sensor.a"], production_power=["sensor.pv"]
        )
        assert reading("consumption_power") == 100 and reading("grid_power") == -350
        assert "consumption_energy" not in entry.data
        assert prev in entry.runtime_data.state["closed"]
        hass.services.async_register("notify", "mobile_app_test", collect)
        await edit(
            "notifications",
            notification_target="action:notify.mobile_app_test",
            report_hour=14,
            send_test=True,
        )
        assert calls[-1][0] == "notify" and set(calls[-1][1]) == {"title", "message"}
        assert entry.data["report_hour"] == 14 and "send_test" not in entry.data
        hass.states.async_set(targets[0], "unknown")
        await edit("notifications", email_targets=targets, send_test=True)
        assert "notification_target" not in entry.data and calls[-1][0] == "smtp"
        assert len(calls[-2][1]["message"]) < len(calls[-1][1]["message"])
        await edit("notifications", email_targets=[])
        assert not entry.data["email_targets"]
        await edit("grid", grid_export_positive=False)
        assert "grid_power" not in entry.data
        print(
            "PASS manual sensors, grid polarity, notify action, email only and disabled delivery"
        )
        print("PASS independent counters, sleeping inverter, reload and reconciliation")
        await hass.config_entries.async_unload(entry.entry_id)
        print(
            "PASS HA: 54 sensors, two channels, test, failure isolation, import, close, idempotency, buttons and reload"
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
