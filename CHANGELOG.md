# Changelog

## 0.2.5 — 2026-12-16

- Recover missing solar production between an imported hourly total and the first native lifetime reading. The next periodic check verifies the gap using local Recorder data and adds it once to the open month.
- Keep closed reports, tariffs, daily readings and grid estimates unchanged. Missing or conflicting evidence leaves the ledger untouched.

## 0.2.4 — 2026-12-16

- Edit home and solar sensors, the bidirectional meter and delivery settings independently from **Configure**. CSV import stays available in the same menu.
- Choose a short text notification via a notify entity or an action such as `notify.mobile_app_phone`, HTML email via SMTP, both channels or neither.
- Use the email footer logo hosted by HelioLedger. The email client must allow remote images.
- Add theme-aware banners and a solar ledger icon for Home Assistant.
- Adopt the MIT license.

## 0.2.3 — 2026-12-16

- Highlight savings from self-consumption and distinguish export revenue from the cost of grid purchases.
- Include monthly consumption history and repeat the financial summary for the previous year in January.
- Fill missing historical purchase and export prices when importing a compatible CSV.
