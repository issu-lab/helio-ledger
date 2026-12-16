"""Monthly energy valuation, in EUR. Only the sale credit offsets imports."""

from decimal import ROUND_HALF_UP, Decimal
from math import isfinite

from .model import total

RATES = ("purchase_price", "export_price")
COSTS = (
    "consumption_value",
    "production_value",
    "savings",
    "import_cost",
    "export_equivalent",
    "export_revenue",
    "benefit",
    "net_cost",
)


def rate(value):
    v = float(value)
    if not isfinite(v) or not 0 <= v <= 100 or round(v, 6) != v:
        raise ValueError("Invalid EUR/kWh rate")
    return v


def money(row, prices):
    def amount(metric, tariff):
        quantity = total(row, metric)
        price = prices.get(tariff)
        if price is None or quantity is None:
            return None
        return (Decimal(str(round(quantity, 10))) * Decimal(str(price))).quantize(
            Decimal(".01"), rounding=ROUND_HALF_UP
        )

    vals = [
        amount(m, "purchase_price")
        for m in (
            "consumption",
            "production",
            "self_consumption",
            "grid_import",
            "grid_export",
        )
    ]
    revenue = amount("grid_export", "export_price")
    savings, cost = vals[2:4]
    vals.extend(
        [
            revenue,
            None if None in (savings, revenue) else savings + revenue,
            None if None in (cost, revenue) else cost - revenue,
        ]
    )
    return {
        k: float(v) if v is not None else None for k, v in zip(COSTS, vals, strict=True)
    }


def summary(months, prices, k):
    keys = sorted(j for j in months if j[:4] == k[:4] and j <= k)
    rows = {j: money(months[j], prices.get(j, {})) for j in keys}
    totals = {}
    for field in COSTS:
        values = [r[field] for r in rows.values()]
        totals[field] = round(sum(values), 2) if values and None not in values else None
    return rows, totals
