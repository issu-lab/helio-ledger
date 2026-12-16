<picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/issu-lab/helio-ledger/main/assets/helio-ledger-banner-dark.png">
  <source media="(prefers-color-scheme: light)" srcset="https://raw.githubusercontent.com/issu-lab/helio-ledger/main/assets/helio-ledger-banner-light.png">
  <img src="https://raw.githubusercontent.com/issu-lab/helio-ledger/main/assets/helio-ledger-banner-light.png" alt="HelioLedger — Solar energy and savings" width="100%">
</picture>

<div align="center">

[![Status](https://img.shields.io/badge/status-active_development-F800FF?style=flat-square)](#project-status)
[![Release](https://img.shields.io/github/v/release/issu-lab/helio-ledger?style=flat-square&label=release)](https://github.com/issu-lab/helio-ledger/releases)
[![Home Assistant](https://img.shields.io/badge/Home%20Assistant-2026.12.0%2B-41BDF5?style=flat-square&logo=homeassistant&logoColor=white)](https://www.home-assistant.io/)
[![Marketplace](https://img.shields.io/badge/Home%20Assistant-Marketplace-41BDF5?style=flat-square&logo=homeassistant&logoColor=white)](#install-with-home-assistant-marketplace)
[![License](https://img.shields.io/badge/license-MIT-F800FF?style=flat-square)](LICENSE)

**See how much solar energy you used at home, what it saved you and what you earned from exports.**

</div>

HelioLedger runs locally in Home Assistant. It combines readings from your home, solar inverter and optional grid meter into a monthly energy report. Each installation keeps its own history, prices and notification settings. The integration reads sensors and never controls loads.

## Project Status

| Field | Current state |
|---|---|
| Maturity | 🟡 Active development |
| Used in my homelab | Yes, for solar monitoring and monthly email |
| Recommended for production | Not yet. Check coverage and compare readings with your meters. |
| Setup difficulty | 🟡 Intermediate. Requires matching sensors, units and grid direction. |
| Documentation | [Setup](#setup), [CSV format](CSV.md) and [report examples](#report-examples) |
| Source version | 0.2.5 · [Changelog](CHANGELOG.md) |
| Home Assistant | 2026.12.0 or later · tested with 2026.12.2 |

> [!IMPORTANT]
> Amounts cover the energy component only. Fixed fees and other charges are excluded. When coverage is partial, grid and consumption figures may describe different periods. Check the warning before comparing them.

## Why It Exists

A panel can produce energy you use immediately or energy you sell to the grid. These have different values. HelioLedger uses the purchase price for avoided purchases and the export price for revenue, so you can see both amounts separately.

## Features

- Combine multiple home and solar meters into one total per energy flow.
- Measure grid exchanges with a signed power sensor or estimate them from consumption and production.
- Keep readings and tariffs across restarts and overnight inverter outages.
- Receive short notifications, HTML email or both. January includes the previous year.
- Import compatible CSV history and export snapshots for migration.

## How It Works

HelioLedger samples power when readings change and every 30 seconds. When you select lifetime energy counters, it uses their increments for that group. It saves recorded values locally and flags gaps. [Measurement details](#measurements-and-quality) explain how missing readings affect the totals.

## Report Examples

In this fictional month the home consumed 1,230 kWh. Solar covered 340 kWh directly, saving **€81.60** at €0.24/kWh.

| Energy flow | kWh | Estimate |
|---|---:|---:|
| Grid purchases | 890 | €213.60 |
| Self-consumption | 340 | €81.60 saved |
| Without solar | 1,230 | €295.20 |
| Grid exports | 230 | €23.00 earned |

At €0.10/kWh for exports, solar provided **€104.60** in combined savings and revenue. Net energy cost was **€190.60**.

[Monthly text](examples/notification.txt) · [Annual text](examples/notification-annual.txt) · [Monthly email](examples/email.html) · [Annual email](examples/email-annual.html)

Download the HTML examples and open them in a browser to see the email layout. The footer logo loads from GitHub when remote images are enabled.

## Install with Home Assistant Marketplace

<!-- ha-marketplace:exclude-start -->
[Open HelioLedger in Marketplace](https://my.home-assistant.io/redirect/marketplace_repository/?owner=issu-lab&repository=helio-ledger&category=integration)

<!-- ha-marketplace:exclude-end -->
On Home Assistant 2026.12 or newer, open **Settings → Marketplace → Add from link**. Connect GitHub if prompted. Enter `https://github.com/issu-lab/helio-ledger`, choose **Integration** if asked and install. Restart Home Assistant and add **HelioLedger** under **Settings → Devices & services**.

Back up your configuration before installation. If you are carrying over the open month, take the snapshot before adding the new instance.

## Setup

Enable Sun and file uploads for CSV import. Use a distinct site name. Open **Configure** to edit consumption and solar sensors, the grid meter, notifications or CSV history independently. **Reconfigure** still opens the full form, including the site name.

1. Select one or more non-overlapping whole-house load power sensors and solar power sensors in W, kW or MW. The sum of the floor loads works too. Never include a main meter together with its sub-meters.
2. Optionally select lifetime consumption and production counters in Wh, kWh or MWh. Each group replaces power integration for that metric. Use all corresponding circuits. Avoid daily, monthly and yearly totals. No dependency on an inverter brand or another custom component.
3. Optionally select a signed grid power meter. Import is positive by default. Change the sign setting for export-positive meters. Import and export counters must be provided as a pair alongside measured grid power.
4. Choose a short text destination (a notify entity or a registered notify action marked ⚡), HTML email via SMTP recipient entities, or both. Leave both blank to monitor silently. The optional test sends a clearly marked fictional report immediately. Test only with intended destinations.

To add a line meter later, open **Configure → Grid and bidirectional meter**. Choose the signed power sensor and check its sign while importing. Keep it separate from whole-house load. Measured flows replace estimates going forward. Previously recorded samples and closed months are retained. Clear the grid fields to resume estimation.

## Tariffs and economic balance

Open the HelioLedger device and set **Purchase price** and **Export price** independently. The two number entities accept 0–100 EUR/kWh with up to six decimal places. They start unset. Zero explicitly means free energy or no export compensation. No prices or totals are read from Energy Report. The test report uses fictional rates when neither price is set.

A price change recalculates the entire current calendar month and carries forward until changed. Earlier months keep their rates, even if the notification is still pending. Monetary amounts are rounded to cents each month. Annual totals sum those monthly amounts. An annual financial total is unavailable when any recorded month lacks an input it needs. Months without any readings are omitted and the report flags incomplete history. These estimates apply only to the recorded energy. They exclude fixed fees and other bill components.

| Monthly figure | Calculation |
|---|---|
| Cost without solar | Consumption × purchase price |
| Equivalent solar value | Generation × purchase price |
| Savings | Direct self-consumption × purchase price |
| Grid cost | Imports × purchase price |
| Equivalent export value | Exports × purchase price |
| Estimated revenue | Exports × export price |
| Solar benefit | Savings + estimated revenue |
| Net energy cost | Grid cost − estimated revenue |

Only revenue offsets purchases. A negative net means estimated revenue exceeded the energy purchase cost. Missing tariffs or energy readings remain unknown. Both notifications lead with estimated savings from self-consumption and any flow coverage warning. Each summary pairs kWh with grid purchase cost, avoided purchases, hypothetical cost without solar and actual export tariff valuation. Solar benefit combines avoided purchases with export revenue and is shown separately. The December email includes a breakdown for the reporting year.

## Measurements and quality

Each device exposes six power sensors, five aggregated energy totals for today, this month, last month and this year, eight monetary amounts for this month, last month and this year, two month-to-date percentages and two signed reconciliation gaps in kWh. Entity IDs start with `sensor.helio_ledger_`. Stored identifiers use the config entry ID, independent of the display name.

Without a grid meter, net power equals load minus solar. Direct self-consumption equals solar minus exports, floored at zero. Self-consumption rate divides this value by production. Self-sufficiency divides it by consumption. The two gaps compare consumption with self-consumption plus imports and production with self-consumption plus exports. Mixed sources can disagree. Gaps are diagnostic and never change recorded amounts.

Samples run on source changes and every 30 seconds. Power-only intervals longer than 180 seconds and missing samples leave gaps. Each configured cumulative meter has its own persistent baseline. A decrease resets that meter's baseline without subtracting previously recorded energy. Other meters continue contributing independently. Only the aggregate is exposed. An unavailable inverter below the horizon contributes zero solar power. Missing daytime solar stays unknown. Regular counter increments are prorated at period boundaries. When cumulative readings resume after missing data or a restart, a positive difference is credited once at the first valid reading and marked reconstructed. It does not create fictitious covered time. A gap across midnight or month end can shift recovered energy to the new period. Direct self-consumption and estimated grid flows cannot be recovered from consumption and production totals alone. The inverter can go offline at night without losing the day's stored production. Daily totals restart at local midnight and are not reconstructed from monthly imports. Use lifetime meters with stable identifiers and avoid switching devices behind the same entity ID. A non-updating sensor that still reports a valid number can appear covered. Coverage measures usable intervals, not meter accuracy.

Energy attributes include coverage and contributions by origin. Ratios and comparisons require at least 99.5% known coverage for their inputs. Ratios also require a positive denominator and plausible values. Reports flag reconciliation gaps exceeding both 0.1 kWh and 2% when all five monthly totals have sufficient coverage.

## Monthly reports

The first minute check after 09:00 local time on day one closes the previous month by default. Choose another hour from 0 to 23. After downtime the next check closes overdue recorded months. Entirely missing months stay blank in the year-to-date table. No data is invented for downtime.

- Standard delivery sends compact text through `notify.send_message` for entities or directly through a selected action such as `notify.mobile_app_phone`.
- Email calls `smtp.send_message` with a detailed plain text alternative and responsive HTML. SMTP recipients share one call. An unavailable recipient can prevent the group email. No SMTP credentials are stored here.
- From January to November the short email highlights estimated net cost, solar benefit and the five aggregate flows. A compact consumption chart covers January through the selected month, followed by the recorded total and average over available months. The standard message lists up to three prior months. When exchange data is incomplete, check the coverage beside the cost figures before using them as monthly estimates. Unavailable amounts appear as dashes.
- December closes on January 1 with a single combined December and annual email. Both channels repeat the four-row summary for the previous year using each month’s own rates. The email adds coverage, changes versus last month and the same month last year, monthly bars, energy and financial tables, totals and averages over available months including partial values. Asterisks mark incomplete or unknown coverage.
- Failure on one channel leaves a persistent Home Assistant notification and does not suppress the other channel. A successful service call cannot guarantee inbox delivery. Closure is saved before dispatch. Interrupted or failed sends require manual resend to avoid automatic duplicates.
- Device buttons export a CSV snapshot, send a test or resend the latest closed report, including imported months. **Resend latest closed report** is available once the device has a closed month and a destination. It renders from the saved energy and monthly rates and sends to all currently configured channels without changing the ledger. **Send test monthly report** is available before the first close and always uses the compact layout.

## Storage and recovery

Back up the complete Home Assistant configuration including hidden storage. Per-entry state is saved every minute and on clean unload. A crash can lose the last unsaved interval. The private directory `/config/helio_ledger/<entry_id>/` contains annual CSVs of closed months, a replaceable snapshot CSV, monthly HTML for local viewing or printing to PDF, and native hourly JSON files grouped by UTC month. The latter preserve source contributions and seconds across repeated local hours. CSV imports do not reconstruct hourly records, entity registry entries or Recorder history. Monitor disk use and preserve exports before deleting a configuration.

To migrate in parallel, take the old snapshot **before adding** the new instance if carrying over the open month. Leave the existing integration, dashboards and automation references unchanged. Import with a preview and compare both sets of sensors over matching intervals. If the new instance is already collecting, use only earlier closed months. CSV import never sends reports. To roll back, disable HelioLedger and retain the old integration.

### Recovering production at import

If an imported solar total stops at the last complete hour, HelioLedger checks the open month on its minute timer. Recovery requires one lifetime PV meter, Recorder history at setup and consistent hourly totals before and after the handover. The integration counts only the missing increase as reconstructed production. Monthly and yearly totals reflect the adjustment. Daily and hourly readings, grid exchanges and coverage stay unchanged.

Keep Recorder history until the check succeeds. Missing evidence is retried hourly while that month is current. No reimport is needed. Multiple PV counters, resets or inconsistent readings can prevent automatic recovery.

## Fill missing historical prices

In **Configure → Import CSV history**, upload a HelioLedger CSV and optionally enter a fallback purchase price, export price or both. Leave fields blank to keep missing values unknown. Zero is a valid price. The preview identifies existing months receiving prices only. Review the site, months and fallback values before confirming.

To complete an earlier import, reuse its original file with **Closed months only** enabled. Identical closed energy records can receive missing rates without adding any energy. Existing prices take precedence over fallback values. An explicit conflict with a stored price or a difference in closed energy records blocks the batch. Confirmation regenerates affected CSV and HTML files without dispatching messages. Use **Resend latest closed report** for a fresh copy.

## Limitations

The model assumes solar is the only local generation and export source. Batteries and vehicle-to-grid operation require different accounting. Verify the direction of your grid meter before relying on estimates. A physical bidirectional meter and delivery to your phone still need validation in your installation.

## Development

Run with Python 3.14 and Home Assistant 2026.12.2, including its SMTP dependency. Tests use temporary configuration and simulated recipients.

```sh
python -m pip install -r requirements-test.txt
python -m unittest discover -s tests
python tests/smoke.py
python tests/preview.py
```

## License

[MIT](LICENSE) — Copyright © 2026 iSSU Lab.

> [!TIP]
> **Free to use, welcome to build on.**
>
> You are welcome to use, modify and redistribute HelioLedger under the MIT
> license, including in your own projects. Retain the copyright and license
> notices as required by that license.
>
> **If you build on this project, please credit iSSU Lab and link to the
> [original repository](https://github.com/issu-lab/helio-ledger).**
> This acknowledgment is appreciated, but is not an additional license condition.

<div align="center">

This project is part of the **iSSU Open Homelab ecosystem**.

<a href="https://github.com/issu-lab/Open-Homelab">
  <img src="https://raw.githubusercontent.com/issu-lab/helio-ledger/main/assets/issu-open-homelab-badge.png"
       alt="Explore iSSU Open Homelab"
       width="480">
</a>

</div>
