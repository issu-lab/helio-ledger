"""Public branding, version and package checks without a network connection."""

import hashlib
import json
import re
import struct
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
COMPONENT = ROOT / "custom_components/helio_ledger"
RAW = "https://raw.githubusercontent.com/issu-lab/helio-ledger/main/assets/"


class RepositoryTests(unittest.TestCase):
    def test_version(self):
        version = (ROOT / "VERSION").read_text().strip()
        self.assertEqual(
            json.loads((COMPONENT / "manifest.json").read_text())["version"], version
        )
        self.assertIn("## " + version, (ROOT / "CHANGELOG.md").read_text())

    def test_readme(self):
        readme = (ROOT / "README.md").read_text()
        badge = "issu-open-homelab-badge.png"
        self.assertIn(f'src="{RAW}{badge}"', readme)
        self.assertEqual(
            hashlib.sha256((ROOT / "assets" / badge).read_bytes()).hexdigest(),
            "c895611357eedf31445e6bd6050982914d9a0b1302e64ed459682d4ef91c892d",
        )
        for src in re.findall(r"""<img\b[^>]*\bsrc\s*=\s*['"]([^'"]+)""", readme, re.I):
            self.assertTrue(src.startswith(RAW), src)
            self.assertTrue((ROOT / "assets" / src.removeprefix(RAW)).is_file())
        for theme in ("light", "dark"):
            self.assertIn(
                f'(prefers-color-scheme: {theme})" srcset="{RAW}helio-ledger-banner-{theme}.png"',
                readme,
            )
        for link in re.findall(r"\]\(([^)#]+)\)", readme):
            if not link.startswith("https://"):
                self.assertTrue((ROOT / link).is_file(), link)

    def test_images(self):
        def png(path, width, height, transparent=True):
            data = path.read_bytes()
            self.assertEqual(data[:8], b"\x89PNG\r\n\x1a\n")
            self.assertEqual(struct.unpack(">II", data[16:24]), (width, height))
            if transparent:
                self.assertEqual(data[25], 6)

        for theme in ("light", "dark"):
            png(ROOT / f"assets/helio-ledger-banner-{theme}.png", 5120, 1280)
        png(ROOT / "assets/helio-ledger-social-preview.png", 1280, 640, False)
        png(COMPONENT / "brand/icon.png", 256, 256)
        png(COMPONENT / "brand/icon@2x.png", 512, 512)
        logo = "issu-lab-wordmark-nodus-magenta-high-resolution.png"
        self.assertTrue((ROOT / "assets" / logo).is_file())
        for example in (ROOT / "examples").glob("*.html"):
            self.assertIn(RAW + logo, example.read_text())
