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

Polling the whole snapshot and publishing every row would produce 837 rows per poll, about 240 000 rows per day
at the 5-minute interval. The producer therefore publishes only the rows of the configured watch stations, which
keeps the volume proportional to that list instead of to the size of the network.

## Observed cadence and history

- `realtime2/41010.txt` rows are 10 minutes apart; `latest_obs.txt` mixes stations that report every 10 minutes
  with stations that report hourly, and every row carries its own timestamp.
- Snapshot refresh was measured twice, and the two measurements are deliberately kept apart from any claim about a
  fixed cycle.
  - 2026-11-12, seven fetches 60 seconds apart (10:16:45Z-10:22:47Z): the body was byte-identical in samples 0-3,
    changed once at sample 4 (md5 `e8b1db56` to `c0896d05`, same 99 841 bytes and same 837 rows) and stayed
    identical through sample 6. At that moment the newest observation timestamp moved from `2026 11 12 10 05` to
    `2026 11 12 10 10`. One change in six minutes shows the file is rebuilt at least that often; it does not show
    the length of the cycle.
  - 2026-11-18, seventeen fetches about 60 seconds apart (03:23:17Z-03:43:51Z): four distinct bodies, first seen at
    03:23:17Z, 03:24:17Z, 03:37:49Z and 03:43:51Z. The changes came 1, 13.5 and 6 minutes after the previous one, and
    the 03:37:49Z change kept the same 803 rows and the same newest observation timestamp (`03:25`) while the bytes
    changed (`593fe7f6` to `92a1021f`).
  - Conclusion: the snapshot is regenerated every few minutes with no published schedule, and the interval between
    changes observed so far ranges from one to thirteen minutes. A fixed cycle cannot be derived from this, and the
    earlier "roughly five-minute cycle" wording was wrong.
- What the poll interval actually controls: `latest_obs.txt` is a full snapshot, not a delta, so a poll that comes
  late still sees every row (a station's row stays until it reports again). The interval is **fixed at 5 minutes**:
  288 requests per day and at most five minutes of polling latency, on top of the snapshot's own publish lag, which
  was measured at about 30 minutes against `realtime2` on 2026-11-28. The snapshot also rewrites a row in place: the
  same `(station, timestamp)` can arrive first with `MM` and later with a value (`46059` at `13:50`), which is why
  the producer compares a hash of the values and the Silver rule keeps the newest `ingested_at` per key.
- History: `realtime2` covers the current calendar year per station; the archive at
  `data/historical/stdmet/<STATION>h<YYYY>.txt.gz` returned HTTP 206 for a range request, so per-station, per-year
  history is available for backfill.

## Reuse

These files exist to test shape handling: the two header lines, whitespace splitting, the `MM` missing-value
convention, the field order difference between the snapshot and the per-station file, and the metadata XML. Do
not use them to size the Kinesis stream.
