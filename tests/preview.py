"""Generate both transport previews from the same fictional data."""

import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root))
from custom_components.helio_ledger.model import METRICS, duration
from custom_components.helio_ledger.report import render

now = datetime(2027, 1, 1, 9, tzinfo=ZoneInfo("Europe/Rome"))
months = {}
for n, (house, pv, own) in enumerate(
    [
        (480, 210, 154),
        (520, 210, 165),
        (470, 280, 190),
        (430, 410, 240),
        (390, 530, 255),
        (360, 650, 270),
        (420, 720, 310),
        (580, 780, 420),
        (610, 710, 440),
        (450, 540, 300),
        (448, 392, 230),
        (485, 320, 215),
        (510, 235, 180),
    ]
):
    k = f"2026-{n:02}" if n else "2025-12"
    months[k] = {
        m: {
            "energy": {"meter" if i < 2 else "estimated": v},
            "seconds": duration(k, now) * 0.998,
        }
        for i, (m, v) in enumerate(
            zip(METRICS, (house, pv, own, house - own, pv - own))
        )
    }
report = render("Casa demo", "2026-12", months, now, "it", test=True)
out = root / "examples"
out.mkdir(exist_ok=True)
(out / "email.html").write_text(report["html"] + "\n")
(out / "notification.txt").write_text(
    report["title"] + "\n\n" + report["message"] + "\n"
)
