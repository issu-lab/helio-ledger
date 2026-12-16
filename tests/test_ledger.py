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

    def test_multiple_independent_counters(self):
        months, days, meters = {}, {}, {}
        last = None
        for n, (a, b) in enumerate([(10, 8), (11, None), (12, 10), (0, 14), (1, 15)]):
            current = (
                NOW + timedelta(seconds=n * 30),
                P,
                {"consumption": {"a": a, "b": b}},
            )
            accumulate(months, last, current, False, days=days, baselines=meters)
            last = current
        self.assertEqual(total(months["2027-01"], "consumption"), 10)
        self.assertEqual(days["2027-01-03"]["consumption"]["seconds"], 30)
        self.assertEqual(months["2027-01"]["consumption"]["energy"]["reconstructed"], 2)

    def test_economics(self):
        from custom_components.helio_ledger.pricing import money, summary

        row = {
            m: {"energy": {"meter": v}, "seconds": 100}
            for m, v in zip(METRICS, (1230, 570, 340, 890, 230))
        }
        prices = {"purchase_price": 0.24, "export_price": 0.10}
        self.assertEqual(
            list(money(row, prices).values()),
            [295.2, 136.8, 81.6, 213.6, 55.2, 23, 104.6, 190.6],
        )
        self.assertIsNone(money(row, {"purchase_price": 0.24})["net_cost"])
        self.assertEqual(money(row, {**prices, "export_price": 0})["net_cost"], 213.6)
        _, summed = summary(
            {"2026-01": row, "2026-02": row},
            {
                "2026-01": prices,
                "2026-02": dict(purchase_price=0.20, export_price=0.05),
            },
            "2026-02",
        )
        self.assertEqual(summed["net_cost"], 357.1)
        msg = render(
            "Demo", "2026-12", {"2026-12": row}, NOW, "it", prices={"2026-12": prices}
        )
        self.assertIn("55,20 €", msg["html"])
        self.assertIn("Immissione in rete · 230,00 kWh — 23,00 €", msg["message"])
        for v in ("81,60 €", "23,00 €", "190,60 €"):
            self.assertIn(v, msg["message"])
            self.assertIn(v, msg["html"])

    def test_csv_prices(self):
        months = {"2026-12": record("2026-12")}
        rates = {"2026-12": {"purchase_price": 0.24, "export_price": 0}}
        state = dict(since=NOW.isoformat(), months={}, closed=[], imported=[])
        text = encode(months, NOW, rates)
        out, _ = plan(state, text, NOW)
        self.assertEqual(out["prices"], rates)
        self.assertEqual(out["months"], months)
        for v in ("nan", "-0.1", "0.20"):
            with self.assertRaises(ValueError):
                plan(state, text.replace("0.24", v, 1), NOW)

    def test_short_month_and_full_december(self):
        rows = {k: record(k) for k in ("2026-11", "2026-12")}
        prices = {k: dict(purchase_price=0.24, export_price=0.10) for k in rows}
        monthly = render("Site", "2026-11", rows, NOW, "it", prices=prices)
        annual = render("Site", "2026-12", rows, NOW, "it", prices=prices)
        self.assertNotIn("Consuntivo", monthly["title"])
        self.assertIn("Consuntivo 2026", annual["title"])
        self.assertNotIn("Σ", monthly["html"])
        self.assertIn("Costo netto stimato", monthly["html"])
        self.assertIn("Σ", annual["html"])
        self.assertIn("Andamento consumi", monthly["html"])
        self.assertIn("Media mensile", monthly["html"])
        self.assertNotIn("Progressivo 2026 · €", monthly["html"])
        self.assertIn("Progressivo 2026 · €", annual["html"])

    def test_economic_priority(self):
        k = "2026-11"
        rows = {k: record(k)}
        rows[k]["grid_import"]["seconds"] /= 2
        rates = {k: dict(purchase_price=0.24, export_price=0.10)}
        result = render("Site", k, rows, NOW, "it", prices=rates)
        for part in ("message", "html"):
            text = result[part]
            self.assertLess(text.index("50,40 €"), text.index("50,00%"))
            self.assertLess(text.index("Consumo in bolletta"), text.index("480,00"))
            self.assertIn("61,40 €", text)
            self.assertIn("53,80 €", text)
        rates[k]["export_price"] = 1
        credit = render("Site", k, rows, NOW, "it", prices=rates)
        self.assertIn("Ricavo netto stimato 45,20 €", credit["message"])
        del rates[k]["export_price"]
        unknown = render("Site", k, rows, NOW, "it", prices=rates)
        self.assertIn("Costo netto stimato Non disponibile", unknown["message"])

    def test_new_year_summary(self):
        rows = {k: record(k) for k in ("2026-11", "2026-12", "2027-01")}
        rates = {k: dict(purchase_price=0.24, export_price=0.10) for k in rows}
        rates["2026-11"]["purchase_price"] = 0.20
        result = render("Site", "2026-12", rows, NOW, "it", prices=rates)
        for part in ("message", "html"):
            text = result[part]
            self.assertEqual(text.count("Consumo in bolletta"), 2)
            self.assertIn("Anno parziale", text)
            self.assertIn("92,40 €", text)
            self.assertIn("211,20 €", text)
        self.assertIn("Immissione in rete · 220,00 kWh — 22,00 €", result["message"])
        self.assertIn('alt="iSSU Lab"', result["html"])
        self.assertNotIn("<img", result["message"])

    def test_fill_closed_prices(self):
        state = dict(
            since=NOW.isoformat(), months={}, closed=[], imported=[], prices={}
        )
        original = {"2026-11": record("2026-11"), "2026-12": record("2026-12")}
        text = encode(original, NOW)
        defaults = {"purchase_price": 0.24, "export_price": 0.1}
        imported, _ = plan(state, text, NOW, True)
        imported["prices"]["2026-11"] = {"export_price": 0}
        fixed, changes = plan(imported, text, NOW, True, defaults)
        self.assertEqual(changes, list(original))
        self.assertEqual(
            fixed["prices"]["2026-11"], dict(purchase_price=0.24, export_price=0)
        )
        self.assertEqual(fixed["prices"]["2026-12"], defaults)
        for k in ("months", "closed", "imported"):
            self.assertEqual(fixed[k], imported[k])
        self.assertFalse(plan(fixed, text, NOW, True, defaults)[1])
        with self.assertRaises(ValueError):
            plan(fixed, text.replace("480", "490", 1), NOW, True, defaults)

    def test_csv_prices_over_defaults(self):
        state = dict(
            since=NOW.isoformat(), months={}, closed=[], imported=[], prices={}
        )
        k = "2026-11"
        text = encode({k: record(k)}, NOW, {k: {"purchase_price": 0.42}})
        out, _ = plan(
            state, text, NOW, True, {"purchase_price": 0.24, "export_price": 0}
        )
        self.assertEqual(out["prices"][k], dict(purchase_price=0.42, export_price=0))
        with self.assertRaises(ValueError):
            plan(state, text, NOW, True, {"export_price": -1})
