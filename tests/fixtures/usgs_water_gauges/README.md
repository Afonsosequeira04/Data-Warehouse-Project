# USGS Water Data gauges fixtures

Real payloads captured during the P4c spike on 2026-11-12. Nothing here is synthetic and nothing was edited by
hand: every file is byte-exact as returned by the service.

Source: USGS Water Data OGC API, `https://api.waterdata.usgs.gov/ogcapi/v1/`.

- Latest value per time series: `collections/latest-continuous/items`
- Continuous window (backfill and overlapping polls): `collections/continuous/items`

No credential was used, so nothing had to be redacted. An optional free API key raises the rate limit
(`api_key` query parameter or `X-Api-Key` header); the producer does not need one at its request volume.

The legacy `https://waterservices.usgs.gov/nwis/iv/` service still answered with HTTP 200 during the spike, but
its own site carries the banner "WaterServices will be permanently shut down on February 22nd, 2027. Requests
will be intentionally slowed down and there will be intentional outages beginning in January 2027. Users must
migrate to https://api.waterdata.usgs.gov." The OGC API is therefore the only endpoint this project uses.

## Observed response format

- GeoJSON `FeatureCollection`. Top-level keys: `type`, `features`, `numberReturned`, `links`, `timeStamp`.
- One feature per observation, with `geometry` (a `Point`, `[lon, lat]`) and `id` (a UUID, not stable across
  series in any documented way).
- `properties` keys, all present: `time_series_id`, `monitoring_location_id`, `parameter_code`, `statistic_id`,
  `time`, `value`, `unit_of_measure`, `approval_status`, `qualifier`, `last_modified`, `method_category`.
- `monitoring_location_id` is prefixed with the agency: `USGS-01646500`.
- `value` is a **string**, not a number (`"1770"`). It is **null** when the sensor reports no value.
- `qualifier` is a list of strings or null. Observed values: `null`, `["LESSTHAN"]` (a value of `0.00` meaning
  "less than the reporting precision") and `["DRY"]` (no water; `value` is null).
- `approval_status` was `Provisional` in every sample row.
- `statistic_id` is `00011` (`INSTANTANEOUS`) for continuous values; `00003` is `MEAN`, `00001` `MAXIMUM`.
- `time` and `last_modified` are RFC 3339 with a UTC offset (`+00:00`).
- `unit_of_measure` was `ft^3/s` for parameter `00060` (discharge) and `ft` for `00065` (gage height).
- `limit` above 50 000 is rejected before any data is returned; unknown query parameters are silently ignored
  (for example `cursor=abc` returned normal results).

## Files

| File | Bytes | What it is |
|---|---|---|
| `latest_continuous_2series.json` | 2929 | `latest-continuous` for `USGS-01646500`, parameters `00060` and `00065`, byte-exact |
| `continuous_01646500_30min.json` | 5253 | `continuous` window of 30 minutes for `USGS-01646500` `00060`: 5 observations at a 5-minute cadence |
| `continuous_dry_08062800.json` | 2397 | `continuous` for `USGS-08062800` `00065`: `value` null with `qualifier ["DRY"]` |
| `error_limit_exceeded.json` | 116 | HTTP 400 body for `limit=100000` |

## Measured volume (2026-11-12)

| Query | Result |
|---|---|
| `latest-continuous` for one site, both parameters | 2 features, 2.9 KB |
| `continuous` for one site and parameter, 30 minutes | 5 features, 5.3 KB |
| `continuous` for two sites and both parameters, 15 minutes | 8 features, 7.5 KB |
| `continuous` for `state_code=48` (Texas), both parameters, 15 minutes | 1 458 features, 1.04 MB |
| `latest-continuous` for `state_code=48`, both parameters | 1 634 series (700 `00060`, 934 `00065`) |
| `latest-continuous` for the whole country, `00060` only | 14 268 series, 10.2 MB |

The national and state-wide queries exist to bound the design, not as a proposal: 1 634 series polled every five
minutes is about 470 000 rows per day. The producer therefore polls a bounded watch list of sites, not a state
and not the country, and the response size grows linearly with the number of series.

## Observed cadence and history

- `USGS-01646500` `00060` returned values at 5-minute steps (`09:30`, `09:35`, `09:40`, ...).
- `continuous` returned 15-minute data for 2000, 2007 and 2015 windows, so historical backfill is available
  well beyond the streaming window.
- `daily` returned values for June 1990, so the daily series goes back further than the tested window.
- Pagination uses `offset`; `skip` is rejected as an unknown property, and unknown parameters are ignored.

## Reuse

These files exist to test shape handling, not volume: the feature/property schema, `value` as a string, the
null-`value` plus `["DRY"]` case, `["LESSTHAN"]`, the 50 000 limit error, and multi-site queries. Do not use them
to size the Kinesis stream or to choose a station set.
