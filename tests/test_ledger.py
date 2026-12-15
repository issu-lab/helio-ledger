import sys
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from custom_components.helio_ledger.archive import decode, encode, plan
from custom_components.helio_ledger.model import (
    METRICS,
    accumulate,
    balance,
    duration,
    total,
)
from custom_components.helio_ledger.report import render

Z = ZoneInfo("Europe/Rome")
NOW = datetime(2027, 1, 3, tzinfo=Z)
P = balance(1200, 400, None, False)


def record(k):
    return {
        m: dict(energy={"meter": v}, seconds=duration(k, NOW))
        for m, v in zip(METRICS, (480, 320, 210, 270, 110))
    }


class Tests(unittest.TestCase):
    def test_calendar(self):
        for k, h in [("2026-03", 743), ("2026-10", 745), ("2024-02", 696)]:
            self.assertEqual(duration(k, NOW), h * 3600)
        months = {}
        t = NOW.replace(day=1)
        accumulate(
            months,
            (t - timedelta(seconds=30), P, {}),
            (t + timedelta(seconds=30), P, {}),
            False,
        )
        for k in ("2026-12", "2027-01"):
            self.assertAlmostEqual(total(months[k], "consumption"), 0.01)
            self.assertEqual(months[k]["grid_import"]["seconds"], 30)

    def test_gaps_and_resets(self):
        months = {}
        accumulate(months, (NOW, P, {}), (NOW + timedelta(seconds=181), P, {}), False)
        self.assertFalse(months)
        accumulate(
            months,
            (NOW, P, {"grid_import": 5}),
            (NOW + timedelta(seconds=10), P, {"grid_import": 1}),
            True,
        )
        self.assertNotIn("grid_import", months["2027-01"])
        self.assertIsNone(balance(None, 100, None, False)["grid"])
        self.assertEqual(balance(10, 100, -45, True)["self_consumption"], 55)

    def test_upload(self):
        state = dict(since=NOW.isoformat(), months={}, imported=[], closed=[])
        values = {"2026-12": record("2026-12")}
        text = encode(values, NOW)
        self.assertEqual(decode(text, NOW)[0], values)
        out, changed = plan(state, text, NOW)
        self.assertEqual(changed, ["2026-12"])
        self.assertFalse(state["months"])
        self.assertFalse(plan(out, text, NOW)[1])
        for bad in [
            text.replace("480", "nan"),
            text.replace("480", "-1"),
            text.replace("closed", "open"),
            text + text.splitlines()[1],
            text.replace("consumption,", "bogus,"),
        ]:
            with self.assertRaises(ValueError):
                plan(state, bad, NOW)
        with self.assertRaises(ValueError):
            plan(out, text.replace("480", "481"), NOW)

    def test_parallel_prefix(self):
        state = dict(
            since=NOW.isoformat(),
            months={"2027-01": {"production": dict(energy={"meter": 1}, seconds=60)}},
            imported=[],
            closed=[],
        )
        text = encode({"2027-01": record("2027-01")}, NOW)
        out, _ = plan(state, text, NOW + timedelta(minutes=1))
        self.assertEqual(total(out["months"]["2027-01"], "production"), 321)
        with self.assertRaises(ValueError):
            plan(out, text, NOW)
        state["since"] = (NOW - timedelta(seconds=1)).isoformat()
        with self.assertRaises(ValueError):
            plan(state, text, NOW)
        self.assertFalse(plan(state, text, NOW, True)[1])

    def test_render(self):
        rows = {
            "2026-12": record("2026-12"),
            "2026-11": record("2026-11"),
            "2027-01": record("2027-01"),
        }
        r = render("<Roof>", "2026-12", rows, NOW, "it")
        self.assertIn("&lt;Roof&gt;", r["html"])
        self.assertIn("960,00", r["html"])
        self.assertIn("43,75%", r["message"])
        self.assertIn("Storico parziale", r["message"])
        rows["2026-12"]["self_consumption"]["seconds"] = None
        self.assertNotIn(
            "Self-sufficiency", render("Lab", "2026-12", rows, NOW, "en")["message"]
        )

    def test_hourly_fall_back(self):
        # The two 02:00 hours in Europe/Rome must remain separate.
        a = datetime(2026, 10, 25, 2, 59, 30, tzinfo=Z, fold=0)
        b = datetime(2026, 10, 25, 2, 0, 30, tzinfo=Z, fold=1)
        months, hours = {}, {}
        accumulate(months, (a, P, {}), (b, P, {}), False, hours)
        self.assertEqual(len(hours), 2)
        self.assertAlmostEqual(total(months["2026-10"], "consumption"), 0.02)
        for row in hours.values():
            self.assertAlmostEqual(total(row, "consumption"), 0.01)

    def test_direct_and_sign(self):
        months = {}
        grid = balance(500, 1000, 45, True)
        accumulate(
            months,
            (NOW, grid, {"grid_import": 2}),
            (NOW + timedelta(seconds=30), grid, {"grid_import": 2.5}),
            True,
        )
        self.assertEqual(months["2027-01"]["grid_import"]["energy"], {"meter": 0.5})
        self.assertEqual(grid["grid_export"], 0)

    def test_sleeping_inverter(self):
        off = balance(500, 0, None, False)
        months = {}
        a = (NOW, off, {"production": None})
        b = (NOW + timedelta(seconds=30), off, {"production": None})
        accumulate(months, a, b, False)
        accumulate(
            months, b, (NOW + timedelta(seconds=60), P, {"production": 800}), False
        )
        self.assertEqual(
            months["2027-01"]["production"], {"energy": {"estimated": 0}, "seconds": 30}
        )
