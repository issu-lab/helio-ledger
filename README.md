# HelioLedger

Local Home Assistant integration for solar energy accounting. Track electricity used at home, solar production, direct self-consumption, grid imports and exports. Keep independent histories for several installations. The integration reads sensors and never controls loads.

[Example HTML email](examples/email.html) · [Standard notification](examples/notification.txt) · [CSV format](CSV.md)

## Setup

This is a local development build for Home Assistant 2026.12. Copy the complete `custom_components/helio_ledger` folder into your Home Assistant configuration directory under `custom_components`, restart and add **HelioLedger** under **Settings → Devices & services**. Enable Sun and file uploads for CSV import. Use a distinct site name. Use **Reconfigure** to change sources and recipients. **Configure** opens history import.

1. Select one or more non-overlapping whole-house load power sensors and solar power sensors in W, kW or MW. The sum of the floor loads works too. Never include a main meter together with its sub-meters.
2. Optionally select lifetime consumption and production counters in Wh, kWh or MWh. Each group replaces power integration for that metric. Use all corresponding circuits. Avoid daily, monthly and yearly totals. No dependency on an inverter brand or another custom component.
3. Optionally select a signed grid power meter. Import is positive by default. Change the sign setting for export-positive meters. Import and export counters must be provided as a pair alongside measured grid power.
4. Choose a standard notify entity, SMTP recipient entities configured by Home Assistant, or both. Leave both blank to monitor silently. The optional test sends a clearly marked fictional report immediately. Test only with intended destinations.

The model assumes solar is the only local generation and export source. Batteries and vehicle-to-grid operation require different accounting and are outside this version.

## Measurements and quality

Each device exposes six power sensors, five energy totals for each of this month, last month and this year, two month-to-date percentages and two signed reconciliation gaps in kWh. Entity IDs start with `sensor.helio_ledger_`. Stored identifiers use the config entry ID, independent of the display name.

Without a grid meter, net power equals load minus solar. Direct self-consumption equals solar minus exports, floored at zero. Self-consumption rate divides this value by production. Self-sufficiency divides it by consumption. The two gaps compare consumption with self-consumption plus imports and production with self-consumption plus exports. Mixed sources can disagree. Gaps are diagnostic and never change recorded amounts.

Samples run on source changes and every 30 seconds. Intervals above 180 seconds, counter resets and missing samples leave gaps. An unavailable inverter below the horizon contributes zero solar power. Missing daytime solar stays unknown. Counter increments are prorated at elapsed-time boundaries. A non-updating sensor that still reports a valid number can appear covered. Coverage measures usable intervals, not meter accuracy.

Energy attributes include coverage and contributions by origin. Ratios and comparisons require at least 99.5% known coverage for their inputs. Ratios also require a positive denominator and plausible values. Reports flag reconciliation gaps exceeding both 0.1 kWh and 2% when all five monthly totals have sufficient coverage.

## Monthly reports

The first minute check after 09:00 local time on day one closes the previous month by default. Choose another hour from 0 to 23. After downtime the next check closes overdue recorded months. Entirely missing months stay blank in the year-to-date table. No data is invented for downtime.

- Standard delivery calls `notify.send_message` with compact text.
- Email calls `smtp.send_message` with the same text and responsive HTML. SMTP recipients share one call. An unavailable recipient can prevent the group email. No SMTP credentials are stored here.
- The HTML includes all five flows, coverage, changes versus last month and the same month last year, ratios, monthly bars, totals and averages over available months including partial values. Asterisks mark incomplete or unknown coverage. December reports retain the outgoing year's history.
- Failure on one channel leaves a persistent Home Assistant notification and does not suppress the other channel. A successful service call cannot guarantee inbox delivery. Closure is saved before dispatch. Interrupted or failed sends require manual resend to avoid automatic duplicates.
- Device buttons export a CSV snapshot, send a test or resend the latest closed report, including imported months. Resend uses all configured channels.

## Storage and recovery

Back up the complete Home Assistant configuration including hidden storage. Per-entry state is saved every minute and on clean unload. A crash can lose the last unsaved interval. The private directory `/config/helio_ledger/<entry_id>/` contains annual CSVs of closed months, a replaceable snapshot CSV, monthly HTML for local viewing or printing to PDF, and native hourly JSON files grouped by UTC month. The latter preserve source contributions and seconds across repeated local hours. CSV imports do not reconstruct hourly records, entity registry entries or Recorder history. Monitor disk use and preserve exports before deleting a configuration.

To migrate in parallel, take the old snapshot **before adding** the new instance if carrying over the open month. Leave the existing integration, dashboards and automation references unchanged. Import with a preview and compare both sets of sensors over matching intervals. If the new instance is already collecting, use only earlier closed months. CSV import never sends reports. To roll back, disable HelioLedger and retain the old integration.

## Development

Run with Python 3.14 and Home Assistant 2026.12.2, including its SMTP dependency. Tests use temporary configuration and simulated recipients.

```sh
python -m unittest discover -s tests
python tests/smoke.py
python tests/preview.py
```

Live acceptance, public distribution, final license selection and approved branding are pending.
