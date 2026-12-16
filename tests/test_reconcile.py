"""Conservative recovery of a missing interval in an imported solar month."""

import json
import sys
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from custom_components.helio_ledger.reconcile import bridge, candidate, reconcile

SOURCE = "sensor.solar_total"
MONTH = "2026-06"
SINCE = datetime(2026, 6, 9, 13, 20, tzinfo=ZoneInfo("Europe/Rome"))
HOUR = SINCE.replace(minute=0).timestamp()


class SolarRecovery(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.energy = {"historical": 100, "meter": 3, "reconstructed": 0.5}
        self.state = dict(
            since=SINCE.isoformat(),
            imported=[MONTH],
            closed=[],
            months={MONTH: {"production": {"energy": self.energy, "seconds": None}}},
            meters={"production": {SOURCE: [HOUR + 7200, 1104.25]}},
        )
        self.rows = [
            dict(
                start=SINCE.replace(day=1, hour=0, minute=0).timestamp() - 3600,
                state=1000,
                sum=200,
            ),
            dict(start=HOUR - 3600, state=1100, sum=300),
            dict(start=HOUR, state=1102, sum=302),
        ]

    def test_refuse_ambiguous_evidence(self):
        for initial, rows in [
            (1100.75, self.rows[:-1]),
            (1100.75, self.rows[1:]),
            (1100.75, [*self.rows[:2], dict(self.rows[2], sum=320)]),
            (1100.75, [self.rows[0], dict(self.rows[1], state=None), self.rows[2]]),
            (1100.75, [dict(self.rows[0], state=1001, sum=201), *self.rows[1:]]),
            (1101, self.rows),
            (1100, self.rows),
        ]:
            bridge(self.state, SOURCE, SINCE, initial, rows)
            self.assertNotIn("pv_bridge", self.state)
            self.assertEqual(self.energy["reconstructed"], 0.5)

    def test_only_single_meter_open_import(self):
        for sources in ([], [SOURCE, "sensor.other"], ["sensor.other"]):
            self.assertIsNone(candidate(self.state, sources, SINCE))
        self.assertIsNone(candidate(self.state, [SOURCE], SINCE + timedelta(days=31)))
        self.state["closed"] = [MONTH]
        self.assertIsNone(candidate(self.state, [SOURCE], SINCE))
        self.state["closed"] = []
        self.state["imported"] = []
        self.assertIsNone(candidate(self.state, [SOURCE], SINCE))

    async def test_recorder_bridge_survives_reload(self):
        async def execute(fn, *args):
            return fn(*args)

        ledger = SimpleNamespace(
            config={"production_energy": [SOURCE]},
            state=self.state,
            next_pv_check=0,
            active=True,
            hass=SimpleNamespace(config=SimpleNamespace(components={"recorder"})),
        )
        sample = SimpleNamespace(
            last_updated=SINCE.astimezone(UTC),
            state="1100750",
            attributes={"unit_of_measurement": "Wh"},
        )
        with (
            patch(
                "homeassistant.components.recorder.get_instance",
                return_value=SimpleNamespace(async_add_executor_job=execute),
            ),
            patch(
                "homeassistant.components.recorder.history.get_significant_states",
                return_value={SOURCE: [sample]},
            ),
            patch(
                "homeassistant.components.recorder.statistics.statistics_during_period",
                return_value={SOURCE: self.rows},
            ) as query,
        ):
            for _ in range(2):
                await reconcile(ledger, SINCE + timedelta(hours=2), {"Wh": 0.001})
                ledger.state = json.loads(json.dumps(ledger.state))
                ledger.next_pv_check = 0
            query.assert_called_once()
        self.assertEqual(ledger.state["pv_bridge"]["kwh"], 0.75)
        self.assertEqual(
            self.energy, {"historical": 100, "meter": 3, "reconstructed": 1.25}
        )
        self.assertIsNone(self.state["months"][MONTH]["production"]["seconds"])
