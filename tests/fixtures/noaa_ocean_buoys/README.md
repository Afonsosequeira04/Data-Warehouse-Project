# NOAA ocean buoys fixtures

Real payloads captured during the P4c spike on 2026-11-12. Nothing here is synthetic; the three text files are
trimmed to their first rows, as noted per file, and nothing was retyped.

Source: NOAA National Data Buoy Center (NDBC).

- Latest observation snapshot for all reporting stations: `https://www.ndbc.noaa.gov/data/latest_obs/latest_obs.txt`
- Per-station real-time file (current year, 10-minute rows): `https://www.ndbc.noaa.gov/data/realtime2/<STATION>.txt`
- Station metadata: `https://www.ndbc.noaa.gov/activestations.xml`
- Historical archive: `https://www.ndbc.noaa.gov/data/historical/stdmet/<STATION>h<YYYY>.txt.gz`

No credential is involved, so nothing had to be redacted.

## Observed response format

- Plain text, `text/plain; charset=ISO-8859-1`, one header line plus a units line, both starting with `#`.
- Fixed-width columns, but safely splittable on whitespace. `latest_obs.txt` header:
  `#STN LAT LON YYYY MM DD hh mm WDIR WSPD GST WVHT DPD APD MWD PRES PTDY ATMP WTMP DEWP VIS TIDE`
- `realtime2/<STATION>.txt` header: `#YY MM DD hh mm WDIR WSPD GST WVHT DPD APD MWD PRES ATMP WTMP DEWP VIS PTDY TIDE`
  (the same fields, with `#YY` instead of `#STN`, because the station is the URL).
- Missing values are the literal `MM`, never an empty field and never zero. `TIDE` is `MM` at offshore buoys.
- Units come from the second header line: wind m/s, wave height m, periods seconds, pressure hPa, air and water
  temperature degC, visibility nmi, tide ft.
- Station identifiers are five digits (`41010`, `42001`, `13001`); the same identifier keys the metadata file.
- `activestations.xml` is XML with `station` elements carrying `id`, `lat`, `lon`, `elev`, `name`, `owner`,
  `pgm`, `type`, `met`, `currents`, `waterquality`, `dart`.

## Files

| File | Bytes | What it is |
|---|---|---|
| `latest_obs_2stations.txt` | 476 | First two header lines plus the first two station rows of `latest_obs.txt`, byte-exact trim |
| `realtime2_41010_3rows.txt` | 470 | First two header lines plus the first three rows of `realtime2/41010.txt`, byte-exact trim |
| `activestations_2stations.xml` | 667 | XML prologue, `stations` element with the real `created`/`count` attributes, the original comment and the first two `station` elements, well-formed |

The trims are the only edit: rows were removed from the end, none were changed or reordered.

## Measured volume (2026-11-12)

| Measure | Value |
|---|---|
| `latest_obs.txt` body | 99 841 bytes, 837 stations with a recent observation |
| `activestations.xml` | 273 696 bytes, 1 357 stations |
| `realtime2/41010.txt` | 600 190 bytes (the whole current year at 10-minute rows) |
| Stations reporting wave height (`WVHT` != `MM`) | 524 |
| Stations reporting pressure (`PRES` != `MM`) | 598 |
| Stations reporting both | 459 |

Polling the whole snapshot and publishing every row would produce 837 rows per poll, about 120 000 rows per day
at a 10-minute interval. The producer therefore publishes only the rows of the configured watch stations, which
keeps the volume proportional to that list instead of to the size of the network.

## Observed cadence and history

- `realtime2/41010.txt` rows are 10 minutes apart; `latest_obs.txt` mixes stations that report every 10 minutes
  with stations that report hourly, and every row carries its own timestamp.
- Snapshot refresh, measured by fetching `latest_obs.txt` seven times 60 seconds apart
  (10:16:45Z-10:22:47Z): the body was byte-identical in samples 0-3, changed once at sample 4 (md5 `e8b1db56` to
  `c0896d05`, same 99 841 bytes and same 837 rows) and stayed identical through sample 6. At that same moment the
  newest observation timestamp moved from `2026 11 12 10 05` to `2026 11 12 10 10`. The file is therefore rebuilt
  on a roughly five-minute cycle, which is faster than the 10-minute polling interval proposed for the producer,
  so a poll does not miss a rebuild and does not see the same snapshot twice in a row.
- History: `realtime2` covers the current calendar year per station; the archive at
  `data/historical/stdmet/<STATION>h<YYYY>.txt.gz` returned HTTP 206 for a range request, so per-station, per-year
  history is available for backfill.

## Reuse

These files exist to test shape handling: the two header lines, whitespace splitting, the `MM` missing-value
convention, the field order difference between the snapshot and the per-station file, and the metadata XML. Do
not use them to size the Kinesis stream.
