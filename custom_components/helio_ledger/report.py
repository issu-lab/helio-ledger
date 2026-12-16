"""One report, two transports. The annual view always ends at the selected month."""

from datetime import timedelta
from html import escape

from .model import (
    METRICS,
    aggregate,
    coverage,
    diagnostics,
    duration,
    key,
    start,
    total,
)
from .pricing import COSTS, money, summary


def trend(keys, months, names, fmt, tr):
    """Compact consumption history using the same green-to-violet scale as Energy Report."""
    values = [
        (names[int(j[-2:]) - 1], total(months.get(j, {}), "consumption")) for j in keys
    ]
    valid = [v for _, v in values if v is not None]
    if not valid:
        return "", ""
    low, high = min(valid), max(valid)
    stops = ((30, 147, 84), (229, 176, 39), (224, 67, 80), (155, 0, 159))

    def color(v):
        scale = 3 * (v - low) / (high - low) if high > low else 0
        i = min(2, int(scale))
        return "#" + "".join(
            f"{round(a + (b - a) * (scale - i)):02x}"
            for a, b in zip(stops[i], stops[i + 1])
        )

    bars = []
    for label, v in values:
        bar = (
            ""
            if v is None
            else f'<div style="background:{color(v)};height:8px;width:{100 * v / (high or 1):.2f}%;border-radius:8px"></div>'
        )
        bars.append(f"""<tr><td width="32" style="padding:4px 0">{label}</td>
        <td><div style="height:8px;background:#eee9f2;border-radius:8px">{bar}</div></td>
        <td width="68" align="right">{fmt(v)}</td></tr>""")
    summary = tr("Totale", "Total"), tr("Media mensile", "Monthly average")
    cells = "".join(
        f'<td width="50%" style="padding:10px;font-size:12px;color:#62586c">{label}<br><b style="color:#332048;font-size:15px">{fmt(v)} kWh</b></td>'
        for label, v in zip(summary, (sum(valid), sum(valid) / len(valid)))
    )
    html = f"""<h2 style="font-size:16px;margin:18px 0 4px">{tr("Andamento consumi", "Consumption trend")} · {keys[-1][:4]}</h2>
    <div style="color:#756e7c;font-size:12px">{tr("Valori mensili in kWh", "Monthly values in kWh")}</div>
    <table role="presentation" width="100%" cellspacing="0" style="color:#514a59;font-size:12px;margin:7px 0">{"".join(bars)}</table>
    <table role="presentation" width="100%" style="background:#f5f1f8;border-radius:12px"><tr>{cells}</tr></table>"""
    prior = " · ".join(f"{name} {fmt(v)}" for name, v in values[:-1][-3:])
    return html, (
        tr("Consumi precedenti", "Prior consumption") + " (kWh) · " + prior
        if prior
        else ""
    )


def render(name, k, months, now, language, test=False, prices=None, compact=False):
    it = language.startswith("it")

    def tr(a, b):
        return a if it else b

    def fmt(x):
        if x is None:
            return "—"
        return f"{x:.2f}".replace(".", "," if it else ".")

    labels = tr(
        ["Consumo", "Produzione FV", "Autoconsumo", "Prelievo", "Immissione"],
        [
            "Consumption",
            "Solar production",
            "Self-consumption",
            "Grid import",
            "Grid export",
        ],
    )
    short = tr(
        ["Casa", "FV", "Auto", "Rete ↓", "Rete ↑"],
        ["Home", "PV", "Self", "Grid ↓", "Grid ↑"],
    )
    colors = ["#4267bc", "#ac6600", "#188465", "#ae3867", "#7953a3"]
    year, month = k.split("-")
    keys = [f"{year}-{i:02}" for i in range(1, int(month) + 1)]
    annual = aggregate(months.get(j, {}) for j in keys)
    current = months[k]
    prev = key(start(k, now.tzinfo) - timedelta(days=1))
    marker = "[TEST] " if test else ""
    title = f"{marker}HelioLedger · {name} · {month}/{year}"
    lines = [f"☀️ {marker}HELIOLEDGER · {name}", f"📅 {month}/{year}"]

    def quality(j, m):
        return coverage(months.get(j, {}), m, duration(j, now))

    def complete(j, m):
        return (quality(j, m) or 0) >= 99.5

    def number(row, m):
        return fmt(total(row, m))

    def delta(j, m):
        if not (complete(k, m) and complete(j, m)):
            return "—"
        a, b = total(current, m), total(months[j], m)
        if not b:
            return "—"
        return f"{(a - b) * 100 / b:+.1f}%".replace(".", "," if it else ".")

    prices = prices or {}
    tariffs = prices.get(k, {})
    cost = money(current, tariffs)
    economic, ytd_cost = summary(months, prices, k)

    def euro(v):
        return fmt(v) + " €" if v is not None else "—"

    def tariff(r):
        if r not in tariffs:
            return "—"
        value = f"{tariffs[r]:.6f}".rstrip("0")
        whole, fraction = value.split(".")
        return whole + ("," if it else ".") + fraction.ljust(2, "0") + " €/kWh"

    rate_text = (
        tr("Acquisto ", "Purchase ")
        + tariff("purchase_price")
        + " · "
        + tr("Vendita ", "Sale ")
        + tariff("export_price")
    )
    labels_eur = tr(
        [
            "Costo teorico senza FV",
            "Valore equivalente FV",
            "Risparmio da autoconsumo",
            "Spesa per il prelievo",
            "Immissione a prezzo di acquisto",
            "Ricavo stimato da immissione",
            "Beneficio FV",
            "Costo netto stimato",
        ],
        [
            "Cost without solar",
            "Solar equivalent value",
            "Self-consumption savings",
            "Grid purchase cost",
            "Exports at purchase price",
            "Estimated export revenue",
            "Solar benefit",
            "Estimated net cost",
        ],
    )
    notes = tr(
        ["teorici", "equivalenti", "risparmiati", "di spesa stimata", "equivalenti"],
        ["without solar", "equivalent", "saved", "estimated cost", "equivalent"],
    )
    estimate = tr(
        "Stima della sola energia. Esclusi costi fissi e altre voci di bolletta.",
        "Energy-only estimate. Fixed charges and other bill items excluded.",
    )

    rows = []
    for i, m in enumerate(METRICS):
        q = quality(k, m)
        pct = "—" if q is None else fmt(q) + "%"
        val = number(current, m)
        lines.append(f"{'🔵🟡🟢🔴🟣'[i]} {labels[i]}: {val} kWh")
        amount = cost[COSTS[i]]
        if amount is not None:
            lines[-1] += f" · {euro(amount)} {notes[i]}"
        rows.append(
            f'<tr><td style="color:{colors[i]}">{labels[i]}</td><td><b>{val}</b></td><td>{delta(prev, m)}</td><td>{delta(str(int(year) - 1) + "-" + month, m)}</td><td>{pct}</td></tr>'
        )
    if tariffs:
        lines.append(rate_text)
        lines.append(estimate)
    d = diagnostics(current, duration(k, now))
    ratios = []
    for field, label in (
        (
            "self_consumption_percent",
            tr("Quota autoconsumata", "Self-consumption rate"),
        ),
        ("self_sufficiency_percent", tr("Autosufficienza", "Self-sufficiency")),
    ):
        if d[field] is not None:
            ratios.append(f"{label} {fmt(d[field])}%")
    if ratios:
        lines.append(" · ".join(ratios))
    if delta(prev, "consumption") != "—":
        lines.append(
            "↔️ "
            + labels[0]
            + " "
            + tr("sul mese precedente", "vs last month")
            + " "
            + delta(prev, "consumption")
        )
    ytd = tr("Progressivo", "Year to date")
    lines.append(
        f"📈 {ytd} {year} · {short[0]} {number(annual, 'consumption')} · {short[1]} {number(annual, 'production')} kWh"
    )
    q = [quality(k, m) for m in METRICS]
    if None not in q:
        lines.append(tr("Copertura minima ", "Minimum coverage ") + fmt(min(q)) + "%")
    names = tr(
        "Gen Feb Mar Apr Mag Giu Lug Ago Set Ott Nov Dic",
        "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec",
    ).split()
    warnings = []
    flow_coverage = [quality(k, m) for m in METRICS[2:]]
    limited = any(v is None or v < 99.5 for v in flow_coverage)
    if limited:
        coverage_note = tr("Copertura scambi parziale", "Partial flow coverage")
        if None not in flow_coverage:
            coverage_note += " · " + fmt(min(flow_coverage)) + "%"
        coverage_note += " · " + tr(
            "Netto e beneficio riferiti ai soli dati disponibili",
            "Net cost and benefit cover recorded flows only",
        )

    def net_label(value):
        if value is not None and value < 0:
            return tr("Ricavo netto stimato", "Estimated net earnings")
        return labels_eur[7]

    net = cost["net_cost"]
    missing = tr("Non disponibile", "Unavailable")
    amount = euro(abs(net)) if net is not None else missing
    calculation = (
        " − ".join(
            label + " " + euro(cost[field])
            for label, field in (
                (tr("Prelievo", "Purchases"), "import_cost"),
                (tr("ricavo da immissione", "export revenue"), "export_revenue"),
            )
        )
        if net is not None
        else tr(
            "Servono entrambe le tariffe e i dati di scambio",
            "Both rates and grid readings are required",
        )
    )
    if net is not None and net < 0:
        calculation = (
            tr("Ricavo da immissione ", "Export revenue ")
            + euro(cost["export_revenue"])
            + tr(" − prelievo ", " − purchases ")
            + euro(cost["import_cost"])
        )
    summary_lines = [net_label(net) + " " + amount, calculation]
    banner = f"""<div style="margin-top:16px;font-size:16px">{net_label(net)}</div>
    <div style="font-size:{34 if net is not None else 22}px;font-weight:bold;line-height:1.35">{amount}</div>
    <div style="font-size:14px;line-height:1.45">{calculation}</div>"""
    if limited:
        summary_lines.insert(1, "⚠️ " + coverage_note)
        banner += f'<div style="margin-top:10px;padding:8px;background:#fff2d6;color:#743b08;border-radius:8px;font-size:13px;line-height:1.4">{coverage_note}</div>'
    benefit = ""
    if cost["benefit"] is not None:
        gain = (
            tr("Beneficio fotovoltaico", "Solar benefit")
            + " · "
            + euro(cost["benefit"])
        )
        explanation = (
            tr("Autoconsumo ", "Self-consumption savings ")
            + euro(cost["savings"])
            + tr(" + vendita ", " + export revenue ")
            + euro(cost["export_revenue"])
        )
        summary_lines.extend([gain, explanation])
        benefit = f'<div style="background:#e8f7f1;color:#075b48;padding:12px;border-radius:10px;line-height:1.5;font-size:13px"><b style="font-size:16px">{gain}</b><br>{explanation}</div>'
    if month == "12" and not compact:
        yearly = ytd_cost["net_cost"]
        partial = len(economic) < 12 or any(
            not complete(j, m) for j in economic for m in METRICS[2:]
        )
        annual_text = (
            year
            + " · "
            + net_label(yearly)
            + " "
            + (euro(abs(yearly)) if yearly is not None else missing)
        )
        if partial:
            annual_text += tr(" (dati parziali)", " (partial data)")
        banner += f'<div style="margin-top:12px;font-weight:bold">{annual_text}</div>'
        summary_lines.append(annual_text)
    lines[2:2] = summary_lines
    if any(len(prices.get(j, {})) < 2 for j in economic):
        warnings.append(
            tr(
                "Prezzi mancanti per uno o più mesi",
                "Missing prices for one or more months",
            )
        )
    if any(not complete(j, m) for j in keys for m in METRICS):
        warnings.append(
            tr(
                "Storico parziale o copertura ignota (*)",
                "Partial history or unknown coverage (*)",
            )
        )
    if any("estimated" in annual.get(m, {}).get("energy", {}) for m in METRICS[2:]):
        warnings.append(tr("Scambi stimati inclusi", "Includes estimated flows"))
    if any(v["energy"].get("reconstructed", 0) > 0 for v in annual.values()):
        warnings.append(tr("Dati ricostruiti inclusi", "Includes reconstructed data"))
    for m in METRICS[:2]:
        gap = d[m + "_gap_kwh"]
        if (
            all(complete(k, x) for x in METRICS)
            and gap is not None
            and abs(gap) > max(0.1, total(current, m) * 0.02)
        ):
            warnings.append(
                tr("Scarto ", "Gap ") + labels[METRICS.index(m)] + f" {fmt(gap)} kWh"
            )
    if warnings:
        lines.append("⚠️ " + " · ".join(warnings))
    if month != "12" or compact:
        chart, previous_text = trend(keys, months, names, fmt, tr)
        hints = tr(
            ["senza FV", "equivalente", "risparmio", "spesa", "equivalente"],
            ["without solar", "equivalent", "savings", "expense", "equivalent"],
        )
        detail = []
        for i, m in enumerate(METRICS):
            detail.append(f"""<tr><td style="padding:7px 0;color:{colors[i]}">{labels[i]}</td>
            <td align="right">{number(current, m)}</td>
            <td align="right"><b>{euro(cost[COSTS[i]])}</b><br><span style="font-size:11px;color:#62586c">{hints[i]}</span></td></tr>""")
        progress = f"{labels[1]} {year} · {number(annual, 'production')}&nbsp;kWh"
        change = delta(prev, "consumption")
        comparison = (
            ""
            if change == "—"
            else f"{labels[0]} {change} {tr('sul mese precedente', 'vs last month')}"
        )
        info = [
            x
            for x in [
                progress,
                rate_text if tariffs else "",
                tr("Stima della sola energia", "Energy-only estimate")
                if tariffs
                else "",
            ]
            if x
        ]
        notice = " · ".join(warnings).replace(" (*)", "")
        if None not in q and not limited:
            info.append(
                tr("Copertura minima ", "Minimum coverage ") + fmt(min(q)) + "%"
            )
        html = f"""<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"></head>
        <body style="margin:0;background:#f8f6fa;font:14px Arial,sans-serif;color:#252232">
        <div style="max-width:600px;margin:auto;background:white;border-radius:16px;overflow:hidden;overflow-wrap:anywhere">
        <div style="padding:20px;color:white;background-color:#7130a0;background-image:linear-gradient(125deg,#332048,#7130a0,#b43792)">
        <table role="presentation" width="100%" style="color:white;font-size:13px"><tr><td>{marker}HelioLedger</td><td align="right">{tr("Report mensile", "Monthly report")} · {month}/{year}</td></tr></table>
        <div style="font-size:18px;margin-top:6px">{escape(name)}</div>{banner}</div>
        <div style="padding:12px">{benefit}
        <table width="100%" cellspacing="0" style="margin:10px 0;font-size:13px;border-collapse:collapse">
        <tr style="font-size:11px;color:#62586c"><th align="left">{tr("Energia", "Energy")}</th><th align="right">kWh</th><th align="right">{tr("Valore", "Value")}</th></tr>
        {"".join(detail)}</table>
        <div style="color:#7130a0;font-size:13px;line-height:1.45"><b>{" · ".join(ratios)}</b></div>
        <div style="color:#8a347a;font-size:12px">{comparison}</div>
        {chart}
        <div style="margin-top:8px;border-top:1px solid #ede8f0;padding-top:8px;color:#62586c;font-size:12px;line-height:1.5">{"<br>".join(info)}</div>
        <div style="color:#914931;font-size:12px;line-height:1.5">{notice}</div></div>
        <div style="background:#f7f4f8;color:#62586c;font-size:12px;padding:14px;text-align:center">HelioLedger · iSSU Lab</div></div></body></html>"""
        brief = [
            line for line in lines[2:] if line not in (estimate, " · ".join(ratios))
        ]
        if previous_text:
            brief.insert(
                next(
                    (i for i, line in enumerate(brief) if line.startswith("📈")),
                    len(brief),
                ),
                previous_text,
            )
        return dict(
            title=title,
            message="\n".join([f"{marker}☀️ {name} · {month}/{year}", *brief]).replace(
                " (*)", ""
            ),
            html=html,
        )
    title += " · " + tr("Consuntivo", "Annual review") + " " + year
    peak = max(
        [1] + [total(months.get(j, {}), m) or 0 for j in keys for m in METRICS[:2]]
    )
    history = []
    for j in keys:
        row = months.get(j, {})
        cells = "".join(
            f"<td>{number(row, m)}{'' if complete(j, m) or m not in row else '*'}</td>"
            for m in METRICS
        )
        bars = "".join(
            f'<div style="background:{colors[i]};height:4px;margin:2px 0;width:{(total(row, m) or 0) * 100 / peak:.2f}%"></div>'
            for i, m in enumerate(METRICS[:2])
        )
        history.append(
            f'<tr><th>{names[int(j[-2:]) - 1]}</th>{cells}</tr><tr><td colspan="6" style="padding:0">{bars}</td></tr>'
        )
    totals = "".join(f"<th>{number(annual, m)}</th>" for m in METRICS)
    averages = "".join(
        f"<td>{fmt(total(annual, m) / sum(m in months.get(j, {}) for j in keys)) if m in annual else '—'}</td>"
        for m in METRICS
    )
    finance = monthly_finance = ""
    if any(prices.get(j) for j in keys):
        fields = ("import_cost", "savings", "export_revenue", "net_cost")
        captions = tr(
            ["Spesa", "Risparmio", "Ricavo", "Netto"],
            ["Imports", "Savings", "Revenue", "Net"],
        )

        def cost_row(label, values, bold=False):
            style = ' style="background:#f5f1f8;font-weight:bold"' if bold else ""
            return (
                f"<tr{style}><th>{label}</th>"
                + "".join(f"<td>{fmt(values.get(field))}</td>" for field in fields)
                + "</tr>"
            )

        breakdown = "".join(
            f"<tr><td>{label}</td><td><b>{euro(cost[field])}</b></td></tr>"
            for label, field in zip(labels_eur, COSTS)
        )
        annual_rows = "".join(
            cost_row(names[int(j[-2:]) - 1], economic.get(j, {})) for j in keys
        )
        monthly_finance = f"""<h2 style="font-size:17px">{tr("Bilancio economico", "Energy costs")} · {month}/{year}</h2>
        <p style="font-size:13px;color:#7130a0">{rate_text}</p>
        <table width="100%" style="font-size:13px;border-collapse:collapse">{breakdown}</table>"""
        finance = f"""<h2 style="font-size:17px">{ytd} {year} · €</h2>
        <table width="100%" style="font-size:13px;border-collapse:collapse"><tr><th></th>{"".join(f"<th>{x}</th>" for x in captions)}</tr>
        {annual_rows}{cost_row("Σ", ytd_cost, True)}</table>
        <p style="font-size:12px">{estimate} {tr("Il netto sottrae solo il ricavo dalla spesa di rete.", "Net cost subtracts only export revenue from grid purchases.")}</p>"""

    html = f"""<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
    <style>th,td{{padding:8px 3px;text-align:right;border-bottom:1px solid #ede8f0}}
    th:first-child,td:first-child{{text-align:left}} @media(max-width:480px){{.body{{padding:10px!important}} table{{font-size:11px!important}} .hero{{font-size:16px!important}} th,td{{padding-left:1px;padding-right:1px}}}}</style></head>
    <body style="margin:0;background:#f8f6fa;font:14px Arial,sans-serif;color:#252232">
    <div style="max-width:640px;margin:auto;background:white;border-radius:20px;overflow:hidden;overflow-wrap:anywhere">
    <div style="padding:26px;color:white;background-color:#7130a0;background-image:linear-gradient(135deg,#332048,#7130a0,#b43792)">
    {marker}HelioLedger &nbsp; · &nbsp; {month}/{year}<h1 style="font-size:24px">{escape(name)}</h1>
    {tr("Dicembre e consuntivo annuale", "December and annual review")}{banner}</div>
    <div class="body" style="padding:22px">{benefit}
    <table width="100%" role="presentation" style="background:#f5f1f8;border-radius:14px;margin-bottom:16px"><tr>
    {"".join(f'<td width="50%" style="padding:14px 10px;text-align:left;color:#6f6878;font-size:12px">{labels[i]}<br><b class="hero" style="font-size:20px;line-height:1.75;color:{colors[i]}">{number(current, m)} <small>kWh</small></b></td>' for i, m in enumerate(METRICS[:2]))}
    </tr></table><table width="100%" style="font-size:13px;border-collapse:collapse">
    <tr><th>{tr("Energia", "Energy")}</th><th>kWh</th><th>Δ {prev[-2:]}/{prev[2:4]}</th><th>Δ {month}/{(int(year) - 1) % 100:02}</th><th>{tr("Copert.", "Cover")}</th></tr>
    {"".join(rows)}</table><p style="color:#7130a0;line-height:1.55"><b>{"<br>".join(ratios)}</b></p>
    {monthly_finance}
    <h2 style="font-size:17px">{ytd} {year} · kWh</h2>
    <div style="font-size:12px;color:#62586c;line-height:1.6"><span style="color:{colors[0]}">■ {labels[0]}</span> &nbsp;
    <span style="color:{colors[1]}">■ {labels[1]}</span> · {short[2]} = {labels[2]} · ↓ {labels[3]} · ↑ {labels[4]}</div>
    <table width="100%" style="font-size:13px;border-collapse:collapse"><tr><th></th>{"".join(f"<th>{x}</th>" for x in short)}</tr>
    {"".join(history)}<tr style="background:#f5f1f8"><th>Σ</th>{totals}</tr>
    <tr><th>Ø</th>{averages}</tr></table>
    <p style="font-size:12px">{tr("Ø media dei mesi disponibili · — dato assente o confronto non valido", "Ø average over available months · — missing or not comparable")}</p>
    {finance}
    <div style="color:#914931">{"<br>".join(warnings)}</div></div>
    <div style="padding:18px;background:#f5f1f8;color:#5c476c">HelioLedger &nbsp; · &nbsp; iSSU Lab</div></div></body></html>"""
    return dict(title=title, message="\n".join(lines), html=html)


def demo(name, now, language, rates=None):
    k = key(start(key(now), now.tzinfo) - timedelta(days=1))
    row = {
        m: {"energy": {"estimated": v}, "seconds": duration(k, now)}
        for m, v in zip(METRICS, (1230, 570, 340, 890, 230))
    }
    return render(
        name,
        k,
        {k: row},
        now,
        language,
        True,
        {k: rates or {"purchase_price": 0.24, "export_price": 0.10}},
        compact=True,
    )
