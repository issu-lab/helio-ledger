# HelioLedger CSV v2 and v1 compatibility

HelioLedger 0.2 exports version 2. Append two columns named `purchase_price,export_price` to the v1 header below and use version 2 on every row. Each month must repeat the same two EUR/kWh prices on all five rows. Use a blank for an unknown price and 0 for an explicit zero price. A recovered meter difference may have zero covered seconds. Importing an open v2 month also restores its supplied prices as current device settings. Closed months retain their individual rates.

The v1 example below is still accepted, including snapshots from Energy Balance. Closed v1 months have no tariff history. Optional fallback prices in the import form can fill either or both missing prices. Blank values remain unknown. The active device rates apply to a continued open v1 month. Neither version carries individual meter baselines or daily totals.

Use UTF-8, commas and decimal points. The maximum upload size is 2 MB. Include the exact header and five rows per month. Each origin column is an amount in kWh for that metric. Their sum is the total. Blank means missing. A measured zero must be numeric.

```csv
version,month,status,snapshot_at,metric,covered_seconds,meter,power,estimated,derived,reconstructed,historical
1,2026-11,closed,2026-12-01T09:00:00+01:00,consumption,2592000,480,,,,,
1,2026-11,closed,2026-12-01T09:00:00+01:00,production,2592000,320,,,,,
1,2026-11,closed,2026-12-01T09:00:00+01:00,self_consumption,2592000,,,210,,,
1,2026-11,closed,2026-12-01T09:00:00+01:00,grid_import,2592000,,,270,,,
1,2026-11,closed,2026-12-01T09:00:00+01:00,grid_export,2592000,,,110,,,
```

Use a single ISO timestamp with offset, in the same site time zone. The calendar month at that timestamp is open. Earlier months are closed. Use local calendar months and actual elapsed seconds including daylight saving changes. Leave coverage blank when unknown. Do not duplicate the seconds across several rows for one metric.

| Origin | Meaning |
|---|---|
| meter | Difference between cumulative readings |
| power | Integrated power |
| estimated | Estimated exchange or night-time zero |
| derived | Calculated from measured grid power |
| reconstructed | Reconstructed history |
| historical | Historical total without detailed provenance |

Choose **Configure → Import CSV history**, upload the CSV, review the target and months, then confirm. Closed months only is the default. To continue an open snapshot, uncheck that box. The snapshot must precede the first native sample. A gap between snapshot and startup stays uncovered. No proportional subtraction is attempted. An overlapping interval or a different record for a previously imported month blocks the batch. Identical closed months are skipped unless missing prices can be filled from the file or the optional fallback fields. Explicit CSV prices take precedence over fallbacks. Existing prices are preserved and conflicting explicit prices are rejected. A previously merged open prefix cannot be added twice. The import checks dates and values again on confirmation.

CSV carries no source identity. Check the site before confirming. Monthly totals cannot recreate missing intra-day exchange flows. The private JSON mapping provided by the legacy exporter is for manual source selection only.
