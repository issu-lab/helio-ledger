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


def render(name, k, months, now, language, test=False):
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

    rows = []
    for i, m in enumerate(METRICS):
        q = quality(k, m)
        pct = "—" if q is None else fmt(q) + "%"
        val = number(current, m)
        lines.append(f"{'🔵🟡🟢🔴🟣'[i]} {labels[i]}: {val} kWh")
        rows.append(
            f'<tr><td style="color:{colors[i]}">{labels[i]}</td><td><b>{val}</b></td><td>{delta(prev, m)}</td><td>{delta(str(int(year) - 1) + "-" + month, m)}</td><td>{pct}</td></tr>'
        )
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
    warnings = []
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
    peak = max(
        [1] + [total(months.get(j, {}), m) or 0 for j in keys for m in METRICS[:2]]
    )
    names = tr(
        "Gen Feb Mar Apr Mag Giu Lug Ago Set Ott Nov Dic",
        "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec",
    ).split()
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
    html = f"""<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
    <style>th,td{{padding:8px 3px;text-align:right;border-bottom:1px solid #ede8f0}}
    th:first-child,td:first-child{{text-align:left}} @media(max-width:480px){{.body{{padding:10px!important}} table{{font-size:11px!important}} .hero{{font-size:16px!important}} th,td{{padding-left:1px;padding-right:1px}}}}</style></head>
    <body style="margin:0;background:#f8f6fa;font:14px Arial,sans-serif;color:#252232">
    <div style="max-width:640px;margin:auto;background:white;border-radius:20px;overflow:hidden;overflow-wrap:anywhere">
    <div style="padding:26px;color:white;background-color:#7130a0;background-image:linear-gradient(135deg,#332048,#7130a0,#b43792)">
    {marker}HelioLedger &nbsp; · &nbsp; {month}/{year}<h1 style="font-size:24px">{escape(name)}</h1>
    {tr("Bilancio energetico mensile", "Monthly energy balance")}</div>
    <div class="body" style="padding:22px">
    <table width="100%" role="presentation" style="background:#f5f1f8;border-radius:14px;margin-bottom:16px"><tr>
    {"".join(f'<td width="50%" style="padding:14px 10px;text-align:left;color:#6f6878;font-size:12px">{labels[i]}<br><b class="hero" style="font-size:20px;line-height:1.75;color:{colors[i]}">{number(current, m)} <small>kWh</small></b></td>' for i, m in enumerate(METRICS[:2]))}
    </tr></table><table width="100%" style="font-size:13px;border-collapse:collapse">
    <tr><th>{tr("Energia", "Energy")}</th><th>kWh</th><th>Δ {prev[-2:]}/{prev[2:4]}</th><th>Δ {month}/{(int(year) - 1) % 100:02}</th><th>{tr("Copert.", "Cover")}</th></tr>
    {"".join(rows)}</table><p style="color:#7130a0;line-height:1.55"><b>{"<br>".join(ratios)}</b></p>
    <h2 style="font-size:17px">{ytd} {year} · kWh</h2>
    <div style="font-size:12px;color:#62586c;line-height:1.6"><span style="color:{colors[0]}">■ {labels[0]}</span> &nbsp;
    <span style="color:{colors[1]}">■ {labels[1]}</span> · {short[2]} = {labels[2]} · ↓ {labels[3]} · ↑ {labels[4]}</div>
    <table width="100%" style="font-size:13px;border-collapse:collapse"><tr><th></th>{"".join(f"<th>{x}</th>" for x in short)}</tr>
    {"".join(history)}<tr style="background:#f5f1f8"><th>Σ</th>{totals}</tr>
    <tr><th>Ø</th>{averages}</tr></table>
    <p style="font-size:12px">{tr("Ø media dei mesi disponibili · — dato assente o confronto non valido", "Ø average over available months · — missing or not comparable")}</p>
    <div style="color:#914931">{"<br>".join(warnings)}</div></div>
    <div style="padding:18px;background:#f5f1f8;color:#5c476c">HelioLedger &nbsp; · &nbsp; iSSU Lab</div></div></body></html>"""
    return dict(title=title, message="\n".join(lines), html=html)


def demo(name, now, language):
    k = key(start(key(now), now.tzinfo) - timedelta(days=1))
    row = {
        m: {"energy": {"estimated": v}, "seconds": duration(k, now)}
        for m, v in zip(METRICS, (480, 320, 210, 270, 110))
    }
    return render(name, k, {k: row}, now, language, True)
