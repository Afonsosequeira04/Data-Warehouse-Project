# Data Sources

This document tracks the concrete data sources selected for the platform. Sources are chosen **after** business questions are defined (see `docs/business-questions.md`).

Status values: `Not selected` | `Shortlisted` | `Selected` | `Ready` | `Retired`

`Mode` is mandatory for every source. It determines the ingestion path and the phase that builds it:

- **Streaming** — a long-lived WebSocket consumer runs inside the always-on producers container and publishes each message to Kinesis Data Streams; a Databricks Structured Streaming job lands it in a Bronze stream table. Decided in ADR-008; the runtime is decided in ADR-010 (both accepted 2026-11-12).
- **Polling** — a long-lived loop in the same always-on producers container calls an HTTP API at a fixed interval and publishes each response to Kinesis Data Streams; it follows the same Bronze path as streaming.
- **Batch** — a scheduled MWAA/Airflow task pulls an HTTP API and writes raw JSON to S3; Bronze loads it with COPY INTO (ADR-001).
- **Managed sync** — a Fivetran connector, with no custom ingestion code.

Sources on the Kinesis path have no immutable raw S3 object: Kinesis retains messages for 24 hours and the first persistent copy is Bronze. Rejected messages go to the S3 quarantine prefix.

Everything marked **"To verify in spike"** is unknown today. Each source gets one spike in its phase that records a real sample in `tests/fixtures/` before any ingestion code is written. Do not fill these fields from memory or from another project.

---

## 1. EMSC — Earthquakes

| Property | Value |
|----------|-------|
| **Source Name** | `emsc_earthquakes` |
| **Mode** | Streaming |
| **Type** | Public real-time feed (WebSocket) |
| **Owner/Provider** | EMSC (European-Mediterranean Seismological Centre) |
| **Endpoint** | Real-time: `wss://www.seismicportal.eu/standing_order/websocket` (SockJS alternative `https://www.seismicportal.eu/standing_order`; its `/info` reports `"websocket":true`). Backfill and history: `https://www.seismicportal.eu/fdsnws/event/1/query` (FDSN WS-EVENT) (verified 2026-11-12) |
| **Authentication** | None: no key, token or account. A plain HTTPS GET to the WebSocket path returns HTTP 400 because it needs an upgrade, not because it needs credentials (verified 2026-11-12) |
| **Rate Limits** | No numeric limit is published in the service terms or the FDSN documentation. The provider's own guidance is to use the WebSocket for real time and not to poll the FDSN service repeatedly ("it can overload the fdsn-event service"), which is why the producer holds the socket and uses FDSN only for backfill (verified 2026-11-12) |
| **Response Format** | WebSocket: one JSON text frame per event change, keys `action` (`create` or `update`) and `data` (GeoJSON `Feature` with `geometry` and `id`, where `id` equals `properties.unid`). `properties`: `source_id`, `source_catalog`, `lastupdate`, `time`, `flynn_region`, `lat`, `lon`, `depth`, `evtype`, `auth`, `mag`, `magtype`, `unid`. Frames are 555-572 bytes, no trailing newline, and the body inside `data` is pretty-printed while the prefix is not. No backlog on connect and no heartbeat frame. FDSN backfill: JSON `FeatureCollection` with the same `properties`, or `text`/`xml` |
| **Expected Volume** | WebSocket, measured 2026-11-12T09:46-10:01Z: 6 frames in 900 s (4 `create`, 2 `update`), 24 frames/hour, well under 1 MB/day. FDSN counts: 441 events on 2026-11-11, 26 of them with `minmagnitude=4.5`; 13 366 events in October 2026 |
| **Data Grain** | One message per event revision, not per event: an event produces a `create` and then further `update` frames, and two revisions of the same event arrived three seconds apart. Message identity is (`unid`, `lastupdate`); deduplication in Silver keeps the newest `lastupdate` per `unid` |
| **Polling interval** | Not applicable for the WebSocket: the producer holds the connection and reconnects with backoff. FDSN is used only for backfill, one paginated sweep, not a polling loop |
| **History available for initial backfill** | Yes, through FDSN: earliest event returned is 1998-01-01, `updatedafter` returns events revised after a timestamp, and a single request returns at most 20 000 events (a wider window returns exactly 20 000, so paging uses `offset`) (verified 2026-11-12) |
| **Raw S3 Path Pattern** | Not applicable — Kinesis path; first persistent copy is Bronze. Rejected messages: `s3://<bucket>/quarantine/stream/emsc_earthquakes/` |
| **Destination** | Bronze: `<catalog>.bronze.stream_emsc_earthquakes` (name per ADR-008); Silver/Gold via dbt incremental |
| **Business Questions** | BQ-001 (primary); BQ-005 (corroboration) |
| **Status** | Selected |
| **Notes** | Built in P4c. Streaming path only; ADR-008, ADR-010 and ADR-011 Accepted on 2026-11-12. **Subscription filter: none, and none is needed.** The provider documents no server-side filter parameter; filtering is a client-side decision (its own sample filters on magnitude and a bounding box). At 24 frames/hour and under 1 MB/day, one Kinesis shard is nowhere near its limit, so the producer publishes every message and the hazard filtering belongs to Silver/Gold. Revisit only if the measured rate rises by orders of magnitude. Late revisions of old events do arrive (an `update` for a 2026-11-02 event on 2026-11-12), so Bronze keeps ingestion time, not event time. The feed also retracts events: an observed `{"action":"delete","data":"20261130_0000386"}` message is rejected by the producer with `reason: bad_value_shape` and preserved in Quarantine, so retractions are visible rather than lost; handling them belongs to Silver. Fixtures: `tests/fixtures/emsc_earthquakes/`. |

### Licence and attribution (verified 2026-11-12)

EMSC-CSEM publishes datasets and data-service products under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/);
the real-time page states the same for WebSocket data. Attribution is required and the terms give the form. The
website, the services themselves and the internal databases are not CC BY, and bulk-copying or mirroring them needs
written permission, so the platform stores the messages it consumes and does not mirror the catalogue. Recorded
verbatim from [seismicportal.eu/terms.html](https://www.seismicportal.eu/terms.html):

- "Datasets and products downloaded from our data services are provided under the Creative Commons Attribution 4.0 International (CC BY 4.0) license, which permits reuse, including commercial use, as long as there is attribution."
- "When using data from the SeismicPortal, please give proper credit, for example: *Credit: EMSC-CSEM SeismicPortal, https://www.seismicportal.eu*"
- "Reproducing or redistributing them in whole or in substantial part, for example mirroring the site or bulk-copying a database, requires prior written permission from EMSC-CSEM."

---

## 2. AISstream — Vessel Positions

| Property | Value |
|----------|-------|
| **Source Name** | `ais_vessel_positions` |
| **Mode** | Streaming |
| **Type** | Public real-time feed (WebSocket) |
| **Owner/Provider** | AISstream |
| **Endpoint** | To verify in spike |
| **Authentication** | To verify in spike |
| **Rate Limits** | To verify in spike |
| **Response Format** | To verify in spike |
| **Expected Volume** | To verify in spike (globally high; the spike must measure the volume for the selected feed filter) |
| **Data Grain** | To verify in spike (expected: one position report per vessel per observation) |
| **Raw S3 Path Pattern** | Not applicable — Kinesis path; first persistent copy is Bronze. Rejected messages: `s3://<bucket>/quarantine/stream/ais_vessel_positions/` |
| **Destination** | Bronze: `<catalog>.bronze.stream_ais_vessel_positions` (name proposed in ADR-008); Silver/Gold via dbt incremental |
| **Business Questions** | BQ-001 (supporting); BQ-002 (supporting); BQ-005 (corroboration) |
| **Status** | Selected |
| **Notes** | Built in P8b (high-volume scale-out). Streaming path only; ADR-008, ADR-010 and ADR-011 accepted on 2026-11-12. Volume control matters: the spike must document feed filtering and the producer's bounded window. Terms and licence to be captured in the spike. |

---

## 3. NASA FIRMS — Active Fires

| Property | Value |
|----------|-------|
| **Source Name** | `nasa_firms_fires` |
| **Mode** | Batch |
| **Type** | Scheduled HTTP API |
| **Owner/Provider** | NASA FIRMS |
| **Endpoint** | `https://firms.modaps.eosdis.nasa.gov/api/area/csv/<MAP_KEY>/<DATA_ID>/<AREA_COORDINATES>/<DAY_RANGE>[/<DATE>]`; availability at `/api/data_availability/csv/<MAP_KEY>/<DATA_ID>` (verified 2026-11-08) |
| **Authentication** | API key in the URL path (`<MAP_KEY>`); stored in AWS Secrets Manager as `${project_name}/firms` (`map_key`, optional `base_url`), never in code, fixtures or logs |
| **Rate Limits** | 5000 transactions per 10 minutes per API key (documented). Ingestion issues one request per satellite per run, far below the limit |
| **Response Format** | CSV, 14 columns, no trailing newline. Header: `latitude,longitude,bright_ti4,scan,track,acq_date,acq_time,satellite,instrument,confidence,version,bright_ti5,frp,daynight`. `satellite` is `N` / `N20` / `N21`, `instrument` is `VIIRS`, `version` is `2.0NRT`. The availability endpoint returns CSV `data_id,min_date,max_date` |
| **Expected Volume** | `world/5` on 2026-11-08: NOAA-20 243 788 rows (20.4 MB) and NOAA-21 235 219 rows (19.7 MB), about 155k rows per day combined; `world/1/2026-11-02` for SNPP 35 261 rows (2.9 MB). Small enough for one raw object per satellite per day |
| **Data Grain** | One satellite detection per location and time (one row per hot spot per overpass, per satellite) |
| **Raw S3 Path Pattern** | `s3://<bucket>/api/nasa_firms_fires/ingest_date=YYYY-MM-DD/<object>.csv`; one new object per satellite per `batch_id`, never overwritten |
| **Destination** | Bronze: `<catalog>.bronze.nasa_firms_fires` (three satellites land in one table, discriminated by the CSV `satellite` column) |
| **Business Questions** | BQ-004 (primary); BQ-005 (corroboration) |
| **Status** | Ready |
| **Notes** | Built in P4b and verified end to end on 2026-11-10 (batch `nasa_firms_fires_20261110T005534Z_35c6528c151f`, 139 253 rows into Bronze). Fetched as three separate requests (`VIIRS_SNPP_NRT`, `VIIRS_NOAA20_NRT`, `VIIRS_NOAA21_NRT`); one satellite failing does not stop the others. A request accepts at most 5 days (`world/7` returns HTTP 400 `Invalid day range. Expects [1..5].`), so ingestion reads `data_availability` per satellite and requests an explicit date instead of `DAY_RANGE=5`. An empty day is a valid 122-byte header-only CSV and is not written to raw. **Suomi NPP stopped delivering new observations on 2026-11-02** (NASA Earthdata data alert), so its `max_date` is an end of data rather than a delay; NOAA-20 and NOAA-21 were one day behind on 2026-11-08 and still one day behind on 2026-11-10. Whether the current UTC day keeps filling during the day is still To verify in spike. Observed daily volume on 2026-11-10: NOAA-20 61 601 rows (5.1 MB), NOAA-21 42 391 rows (3.5 MB), SNPP 35 261 rows (2.9 MB) for its last available day. Fixtures: `tests/fixtures/nasa_firms_fires/`. Evidence: `docs/evidence/P4b-evidence.md`. |

### Licence and attribution (verified 2026-11-08)

Data and imagery are freely available and may be stored and redistributed; NASA supports full and open sharing of data. The provider texts below are recorded verbatim.

- Acknowledgement in publications (LANCE), from [earthdata.nasa.gov/data/projects/lance](https://www.earthdata.nasa.gov/data/projects/lance): "We acknowledge the use of data and/or imagery from NASA's Land, Atmosphere Near real-time Capability for Earth observations (LANCE) (https://earthdata.nasa.gov/lance), part of NASA's Earth Science Data and Information System (ESDIS)."
- Image captions, from the [FIRMS FAQ](https://www.earthdata.nasa.gov/data/tools/firms/faq): "when doing so for image captions, please cite it as "NASA FIRMS" and also consider including a direct link to the imagery in FIRMS to allow others to explore the imagery."
- FIRMS-specific acknowledgement, from the same [FIRMS FAQ](https://www.earthdata.nasa.gov/data/tools/firms/faq): "We acknowledge the use of imagery from the NASA LANCE FIRMS (https://earthdata.nasa.gov/firms), part of the NASA Earth Science Data and Information System (ESDIS)."
- Disclaimer, from [earthdata.nasa.gov/data/projects/lance/disclaimer](https://www.earthdata.nasa.gov/data/projects/lance/disclaimer): "LANCE is operated by the ESDIS project. The information presented through LANCE, GIBS, Worldview, and FIRMS are provided "as is" and users bear all responsibility and liability for their use of data."

---

## 4. USGS Water Data — River Gauges

| Property | Value |
|----------|-------|
| **Source Name** | `usgs_water_gauges` |
| **Mode** | Polling |
| **Type** | HTTP polling API (always-on) |
| **Owner/Provider** | USGS |
| **Endpoint** | USGS Water Data OGC API: `https://api.waterdata.usgs.gov/ogcapi/v1/collections/latest-continuous/items` (latest value per series, one feature per site and parameter — this is what the producer polls) and `.../collections/continuous/items` (time window, used for history/backfill). The legacy `waterservices.usgs.gov/nwis/iv/` still answered in the spike but its site says it will be permanently shut down on 2027-02-22, so it is not used (verified 2026-11-12) |
| **Authentication** | None required. An optional free API key (`api_key` query parameter or `X-Api-Key` header) raises the rate limit; the producer does not need one at its request volume (verified 2026-11-12) |
| **Rate Limits** | No numeric anonymous limit is published, and anonymous responses carried no `X-RateLimit-*` headers; the documented behaviour is HTTP 429 "Too Many Requests" once a limit is hit, with API keys giving higher limits. The producer makes one request per poll (all sites in one call), so at a 5-minute poll that is 288 requests per day (verified 2026-11-12) |
| **Response Format** | GeoJSON `FeatureCollection` with `numberReturned`, `timeStamp` and `links`; one `Feature` per observation with a `Point` geometry and a UUID `id`. `properties`: `time_series_id`, `monitoring_location_id` (agency-prefixed, e.g. `USGS-01646500`), `parameter_code`, `statistic_id`, `time`, `value`, `unit_of_measure`, `approval_status`, `qualifier`, `last_modified`, `method_category`. `value` is a **string** and is null when there is no value; `qualifier` is a list or null; `statistic_id` is `00011` (instantaneous). `limit` above 50 000 is rejected and unknown query parameters are silently ignored (verified 2026-11-12) |
| **Expected Volume** | Per series the payload grows linearly: one site and both parameters returned 2 features (2.9 KB) from `latest-continuous` and 5 features (5.3 KB) for a 30-minute window. A bounded watch list of N sites × 2 parameters produces about 2N features per poll. For comparison, Texas alone has 1 634 series for `00060`+`00065` (1 458 features and 1.04 MB for a 15-minute window) and the whole country has 14 268 series for `00060` (10.2 MB), which is why the producer polls a bounded list, not a state or the country |
| **Data Grain** | One observation per time series per timestamp: site + parameter code + statistic + `time`. `USGS-01646500` `00060` reported at a 5-minute cadence; other series report at 15 minutes |
| **Polling interval** | Every 5 minutes, one request to `latest-continuous` for the whole watch list, which returns the newest value per series regardless of how old it is. This keeps the newest value reachable even when a site publishes hours late, which a fixed lookback window cannot do. The cost is the documented limitation: after a site goes offline, the producer receives only its latest value when it returns, and the intermediate values published during the gap are lost; recovering them needs the `continuous` window, which is a backfill concern, not the always-on loop. `continuous` does accept a `last_modified` range filter (`last_modified=<start>/..` returned rows modified since the start, including rows whose `time` was older), which is the documented alternative if catching late rows per poll is ever needed; it is not used by the producer (verified 2026-11-12 and 2026-11-28) |
| **Deduplication key** | (`monitoring_location_id`, `parameter_code`, `time`). `latest-continuous` repeats the last value until the site publishes a new one, so the same observation arrives in consecutive polls; the producer publishes it only when the key is new or the value changed, Bronze keeps every message and Silver deduplicates on the key, keeping the row with the newest `last_modified`. `statistic_id` is constant (`00011`) for this path but is stored so the key can be extended if other statistics are ever ingested |
| **History available for initial backfill** | Yes: `continuous` returned 15-minute data for 2000, 2007 and 2015 windows for `USGS-01646500`, so history predates any streaming use; `daily` returned values for June 1990. Backfill pages with `offset` (`skip` is rejected) and a page is capped at 50 000 observations (verified 2026-11-12) |
| **Missing and estimated values** | A missing value is `value: null` with a `qualifier` list, observed as `["DRY"]` (no water). `["LESSTHAN"]` marks a value of `0.00` that means "less than reporting precision". Every sampled row was `approval_status: Provisional`. The producer must publish these as-is and must not coerce null to zero |
| **Station set** | A static watch list in the producer configuration, validated at startup. Eight sites, each with a `regulated` flag. All eight answered both `00060` and `00065` on 2026-11-28: `USGS-07010000` Mississippi at St. Louis (regulated `true`: navigation locks and dams immediately upstream, plus the upper Mississippi and Missouri reservoir system), `USGS-06813500` Missouri at Rulo (true: mainstem Missouri reservoir system, controlled hundreds of km upstream), `USGS-09404200` Colorado above Diamond Creek (true: Glen Canyon releases), `USGS-07194500` Arkansas near Muskogee (true: Fort Gibson Dam 13 km upstream, Chouteau lock and dam 12 km), `USGS-03294500` Ohio at Louisville (true: McAlpine Locks and Dam 1.5 km upstream, same drainage area), `USGS-08361000` Rio Grande below Elephant Butte (true: Elephant Butte Dam 1.5 km upstream), `USGS-13269000` Snake at Weiser (`partial`: upstream storage and heavy irrigation withdrawals, no large dam inside the 80 km NID scan), `USGS-07336820` Red near De Kalb (`partial`: Lake Texoma on the Washita and Broken Bow on the Mountain Fork moderate the flow, no mainstem dam nearby). The flag matters for BQ-003: a dam release produces a fast rise that is not a flash flood. Cadence measured over six hours on 2026-11-28: 15 minutes for six sites, 30 for `07010000`, 60 for `07336820`, and `09404200` had published nothing for four hours, so freshness is checked per site and a site that returns nothing is logged, not ignored |
| **Raw S3 Path Pattern** | Not applicable — Kinesis path; first persistent copy is Bronze. Rejected messages: `s3://<bucket>/quarantine/stream/usgs_water_gauges/` |
| **Destination** | Bronze: `<catalog>.bronze.stream_usgs_water_gauges` (name per ADR-008) |
| **Business Questions** | BQ-003 (primary); BQ-005 (corroboration) |
| **Status** | Selected |
| **Notes** | Built in P4c. ADR-008, ADR-010 and ADR-011 Accepted on 2026-11-12. Parameters: `00060` (discharge, `ft^3/s`) and `00065` (gage height, `ft`). Fixtures: `tests/fixtures/usgs_water_gauges/`. |

### Licence (verified 2026-11-12)

USGS products are, for the most part, in the public domain. Verbatim from the API documentation page:

- "Although this information product, for the most part, is in the public domain, it also may contain copyrighted materials as noted in the text. Permission to reproduce copyrighted items must be secured from the copyright owner."
- "Any use of trade, firm, or product names is for descriptive purposes only and does not imply endorsement by the U.S. Government."

---

## 5. NOAA — Ocean Buoys

| Property | Value |
|----------|-------|
| **Source Name** | `noaa_ocean_buoys` |
| **Mode** | Polling |
| **Type** | HTTP polling feed (always-on) |
| **Owner/Provider** | NOAA |
| **Endpoint** | Latest observation for every reporting station: `https://www.ndbc.noaa.gov/data/latest_obs/latest_obs.txt`. Per-station real-time file for the current year: `https://www.ndbc.noaa.gov/data/realtime2/<STATION>.txt`. Station metadata: `https://www.ndbc.noaa.gov/activestations.xml`. History: `https://www.ndbc.noaa.gov/data/historical/stdmet/<STATION>h<YYYY>.txt.gz` (verified 2026-11-12) |
| **Authentication** | None: no key, token or account, plain HTTPS GET (verified 2026-11-12) |
| **Rate Limits** | No numeric limit is published on the NDBC pages checked. One request fetches the whole snapshot, so the producer makes 288 requests per day at the fixed 5-minute interval (verified 2026-11-18) |
| **Response Format** | Plain text, `text/plain; charset=ISO-8859-1`, two `#` header lines (names, then units), then fixed-width rows that are safely splittable on whitespace. `latest_obs.txt` columns: `STN LAT LON YYYY MM DD hh mm WDIR WSPD GST WVHT DPD APD MWD PRES PTDY ATMP WTMP DEWP VIS TIDE`; `realtime2` has the same fields with `YY` instead of `STN`, since the station is in the URL. Missing values are the literal `MM`, never an empty field and never zero; `TIDE` is `MM` at offshore buoys. Units: wind m/s, wave height m, periods s, pressure hPa, temperature degC, visibility nmi, tide ft. `activestations.xml` is XML with `station` elements carrying `id`, `lat`, `lon`, `elev`, `name`, `owner`, `pgm`, `type`, `met`, `currents`, `waterquality`, `dart`. The producer publishes one JSON object per row with the parsed fields, every `MM` as `null` and the untouched line in `raw_line`, so the source text survives without pushing whitespace-formatted text through the pipeline (verified 2026-11-12 and 2026-11-28) |
| **Expected Volume** | `latest_obs.txt` was 99 841 bytes with 837 stations reporting, spread over 31 distinct timestamps because stations report at different cadences. 524 stations reported `WVHT`, 598 reported `PRES` and 459 reported both. `activestations.xml` was 273 696 bytes with 1 357 stations; `realtime2/41010.txt` was 600 190 bytes (a whole year of 10-minute rows). Publishing the snapshot would be 837 rows per poll (~240 000 rows/day at the 5-minute interval), so the producer publishes only the configured watch stations (verified 2026-11-12) |
| **Data Grain** | One observation per station per timestamp. Every row carries its own `YYYY MM DD hh mm`, and stations mix 10-minute and hourly reporting in the same snapshot |
| **Polling interval** | Every 5 minutes, one request for the whole snapshot: 288 requests per day and at most 5 minutes of polling latency. The snapshot refresh was measured twice. On 2026-11-12, seven fetches 60 seconds apart saw the body change once in six minutes (newest observation `10:05` to `10:10`). On 2026-11-18, seventeen fetches about 60 seconds apart saw four distinct bodies: changes at 03:24:17Z, 03:37:49Z and 03:43:51Z, that is 1, 13.5 and 6 minutes after the previous change, and the 03:37:49Z change left the newest observation timestamp unchanged at `03:25`. The file is therefore regenerated every few minutes with no published schedule, and no fixed cycle is established by these observations. **The snapshot is also about 30 minutes behind the per-station file**: on 2026-11-28, 16 samples 60 seconds apart (14:06:45Z-14:22:08Z) compared with `realtime2/<STATION>.txt` showed the `13:40` row first appearing at 14:11 and the `13:50` row at 14:22, so the poll interval is not the latency budget — the snapshot's own publish lag is. That lag counts against the freshness SLA of BQ-002 and is accepted here rather than hidden; polling `realtime2` per station would remove it at ten requests per poll. Because every poll re-reads the whole snapshot, the interval costs latency but never completeness: a row stays in the file until the station reports again, so a 5-minute poll cannot lose an observation (verified 2026-11-18 and 2026-11-28) |
| **Deduplication key** | (`station`, `timestamp`) plus a hash of the parsed values. A row is published when the key is new **or** when the hash changed, because the snapshot rewrites rows in place: on 2026-11-28 `46059` at `13:50` first appeared as `WVHT=MM, PRES=1014.4` and later as `WVHT=2.2, PRES=1014.2`. Bronze keeps both versions. The Silver rule is that for the same key the version with the newest `ingested_at` wins, so the corrected row supersedes the incomplete one without deleting the evidence (verified 2026-11-28) |
| **History available for initial backfill** | Yes, per station and per year: `data/historical/stdmet/<STATION>h<YYYY>.txt.gz` returned HTTP 206 for a range request, and `realtime2/<STATION>.txt` holds the current calendar year at a 10-minute cadence (verified 2026-11-12) |
| **Station set** | A bounded watch list of twelve stations in the producer configuration, restricted to stations that actually report the measurements the business questions need. All twelve had `WVHT` and `PRES` present on 2026-11-28. The first ten were chosen for coverage of the Gulf, the Atlantic, the Pacific and Hawaii but nine of them are more than 100 nm offshore (`42001` 180 nm, `42036` 112, `41044` 330, `41046` 335, `46002` 275, `46047` 121, `46059` 357, `51002` 215, `51101` 186; only `44013` is inshore at 16 nm), which pairs badly with terrestrial AIS coverage in BQ-002. Two coastal stations were therefore added: `41009` Canaveral 20 NM and `46026` San Francisco 18 NM. Candidate stations must be checked against the snapshot, not assumed: only 459 of 837 reporting stations had both `WVHT` and `PRES`, and a station can stop reporting (`42040` was missing from the 2026-11-28 snapshot although it is in `activestations.xml`), so a configured station that is absent is logged |
| **Missing and null values** | Everything missing is the literal `MM`; the producer must publish it as null, never as zero, and must not drop a row because one measurement is missing (verified 2026-11-12) |
| **Raw S3 Path Pattern** | Not applicable — Kinesis path; first persistent copy is Bronze. Rejected messages: `s3://<bucket>/quarantine/stream/noaa_ocean_buoys/` |
| **Destination** | Bronze: `<catalog>.bronze.stream_noaa_ocean_buoys` (name per ADR-008) |
| **Business Questions** | BQ-002 (primary); BQ-005 (corroboration) |
| **Status** | Selected |
| **Notes** | Built in P4c. ADR-008, ADR-010 and ADR-011 Accepted on 2026-11-12. Measurements used: wave height (`WVHT`), dominant and average wave period, atmospheric pressure (`PRES`) and pressure tendency, plus wind, air and water temperature as context. Fixtures: `tests/fixtures/noaa_ocean_buoys/`. |

### Licence (verified 2026-11-12)

NDBC is part of the National Weather Service, and the NWS states that its data are in the public domain. Verbatim
from [weather.gov/disclaimer](https://www.weather.gov/disclaimer):

- "The information on National Weather Service (NWS) Web pages are in the public domain, unless specifically noted otherwise, and may be used without charge for any lawful purpose so long as you do not: 1) claim it is your own (e.g., by claiming copyright for NWS information -- see below), 2) use it in a manner that implies an endorsement or affiliation with NOAA/NWS, or 3) modify its content and then present it as official government material."
- "The use of the NWS name ("National Weather Service") and/or visual identifier are protected under trademark law and may not be used without permission from the NWS."

The platform therefore attributes NOAA/NDBC, does not present derived products as official NOAA output, and does not use
the NWS name or logo to identify its own material.

---

## 6. GDACS — Disaster Alerts

| Property | Value |
|----------|-------|
| **Source Name** | `gdacs_disaster_alerts` |
| **Mode** | Polling |
| **Type** | RSS / API polling (always-on) |
| **Owner/Provider** | GDACS (Global Disaster Alert and Coordination System) |
| **Endpoint** | Alert feed (RSS 2.0): `https://www.gdacs.org/xml/rss.xml`. Event list API: `https://www.gdacs.org/gdacsapi/api/events/geteventlist/SEARCH`. Single-event detail: `.../geteventdata?eventtype=<TYPE>&eventid=<ID>` and `.../getepisodedata?eventtype=<TYPE>&eventid=<ID>&episodeid=<EP>`. The producer uses the RSS; the API is used only to look at one event (verified 2026-11-18) |
| **Authentication** | None: no key, token or account (verified 2026-11-18) |
| **Rate Limits** | No numeric limit is published on the pages checked. The feed is a static file rebuilt periodically (measurements 20 and 10 minutes apart on different days, so no fixed cycle) and it answers conditional requests (`If-None-Match` returned HTTP 304 with an empty body), so the producer polls with conditional GET and pays only headers when nothing changed: 288 requests per day at a 5-minute poll, most of them 304 (verified 2026-11-18 and 2026-11-28) |
| **Response Format** | RSS 2.0 XML with `dc`, `geo`, `gdacs`, `glide`, `georss` and `atom` namespaces. Channel metadata plus three build comments (`Records number`, `Start`, `End`). One `<item>` per event with `title`, `description`, `link`, `pubDate`, `guid` (`<eventtype><eventid>`, not a permalink), `geo:Point`, `gdacs:bbox`, `gdacs:cap`, `gdacs:icon`, `gdacs:dateadded`, `gdacs:datemodified`, `gdacs:iscurrent`, `gdacs:fromdate`, `gdacs:todate`, `gdacs:version`, `gdacs:eventtype`, `gdacs:alertlevel`, `gdacs:alertscore`, `gdacs:episodeid`, `gdacs:episodealertlevel`, `gdacs:episodealertscore`, `gdacs:eventname`, `gdacs:severity` (with `unit` and `value`), `gdacs:population`, `gdacs:iso3`, `gdacs:country`, `gdacs:glide` and a `gdacs:resources` block holding one `event_rss` entry. Event types: `EQ`, `TC`, `FL`, `WF`, `DR`, `VO` (verified 2026-11-18) |
| **Expected Volume** | RSS body 719 465 bytes with 235 items on 2026-11-18, and 889 669 bytes with 291 items on 2026-11-12: about 3 KB per item, and an item count that follows how many events changed recently rather than a fixed size. The feed is a rolling window of events modified in the last few days (`datemodified` 2026-11-14 to 2026-11-18 in the second capture), not a catalogue. The API list returned 83 features (120 273 bytes) by default and exactly 100 with all alert levels (verified 2026-11-18) |
| **Data Grain** | One item per event, carrying its current episode: 235 items and 235 distinct `eventid`. The identity is (`eventtype`, `eventid`, `episodeid`); `version` counts revisions of that event record and `datemodified` dates the last one |
| **Polling interval** | Every 5 minutes with conditional GET. The feed has been measured twice and the two measurements disagree, which is the point. On 2026-11-18, two builds: `<!--Start-->` 02:45:03 GMT (served from 02:45:54) and 03:05:01 GMT (served from 03:06:16), 20 minutes apart, identical item content. On 2026-11-28, 22 samples 60 seconds apart (14:04:49Z-14:26:16Z): three builds at 14:05:52Z, 14:16:09Z and 14:26:16Z, about 10 minutes apart, HTTP 304 in between, and only the middle one changed content (170 to 172 items). The build interval therefore varies and no fixed cycle is claimed; a 5-minute poll sees each build within five minutes of publication and returns 304 when the build has not changed. Because the build timestamps move even when no item changed, and `max(datemodified)` did not move when the item count changed, neither is a change signal: the producer compares per-item state (verified 2026-11-18 and 2026-11-28) |
| **Deduplication key** | (`eventtype`, `eventid`, `episodeid`). The producer keeps, per key, the `version`, `datemodified` and a hash of the item and publishes the key when it is new or when any of those three changed; the state is in memory only, dropping keys that leave the feed, and a restart republishes the current items. Bronze keeps every message; Silver deduplicates on that key and keeps the alert-level changes, so an event that escalates from Green to Orange to Red is a fact with history, not a rewritten row (verified 2026-11-28) |
| **History available for initial backfill** | No bulk history. The event list API is capped at 100 features and does not paginate (`limit`, `page` and `offset` are ignored, and `page=2` repeats page 1), and `fromdate`/`todate` select events whose period overlaps the window, so a 2020-01 window returned 100 features including events starting in 2018. Per-event history does exist through `geteventdata` (an `episodes` array) and `getepisodedata`, plus a CAP archive link, but it needs an event id from somewhere else. Backfill is therefore limited to the events still inside the RSS window (verified 2026-11-18) |
| **How an event update appears** | The event keeps `eventtype` and `eventid`; an update arrives as a new `episodeid`, a higher `gdacs:version` and a later `gdacs:datemodified`, while `gdacs:dateadded` stays at creation time. Evidence: tropical cyclone `AKVAN-26` (`TC` / `1001351`) was `version` 6, `episodeid` 6, added 2026-11-16T20:06:39Z and modified 2026-11-18T01:51:24Z, and `geteventdata` listed six episodes; earthquake `1577901` went from `dateadded` 02:22:56Z to `datemodified` 02:42:22Z with `version` 1 and two episodes (verified 2026-11-18) |
| **Raw S3 Path Pattern** | Not applicable — Kinesis path; first persistent copy is Bronze. Rejected messages: `s3://<bucket>/quarantine/stream/gdacs_disaster_alerts/` |
| **Destination** | Bronze: `<catalog>.bronze.stream_gdacs_disaster_alerts` (name per ADR-008) |
| **Business Questions** | BQ-005 (primary) |
| **Status** | Selected |
| **Notes** | Built in P4c. ADR-008, ADR-010 and ADR-011 Accepted on 2026-11-12. **RSS rather than the API**: the RSS carries every alert level (230 Green, 5 Orange, no Red at capture) with no cap, while the API returns only Orange and Red by default and truncates at 100 features with no pagination, which would silently lose events. Order inside the feed is roughly newest first but not strictly sorted (120 breaks in 235 items), so the producer must not rely on item order, and `gdacs:iscurrent` is `false` on 46 of 235 items, so ended events must not be dropped. Fixtures: `tests/fixtures/gdacs_disaster_alerts/`. |

### Licence and attribution (verified 2026-11-18)

GDACS is a cooperation framework of UN OCHA/UNOSAT and the European Commission (JRC and ECHO). The RSS channel
declares `public domain`, while the per-item resource metadata and the Commission's legal notice point at CC BY 4.0.
The platform **treats GDACS content as CC BY 4.0**, because that is the stricter of the two statements and it is the
one attached to the actual event records. Recorded verbatim:

- RSS channel: `<copyright>public domain</copyright>`.
- Per-event resource metadata: "Copyright notice: European Union (CC BY 4.0), reuse is allowed, provided appropriate credit to GDACS is given."
- European Commission legal notice: "Unless otherwise indicated (e.g. in individual copyright notices), content owned by the EU on this website is licensed under the Creative Commons Attribution 4.0 International (CC BY 4.0) licence. This means that reuse is allowed, provided appropriate credit is given and changes are indicated."
- [GDACS terms of use](https://www.gdacs.org/About/termofuse.aspx): "GDACS notifications in the case of earthquakes, tsunamis and tropical cyclones are automatic, produced by algorithms and not reviewed by human experts before being issued. They may be subject to uncertainties and errors." and "GDACS services are not meant to substitute nor to override any official information or alert message from local or national disaster management authorities."

**Attribution string the platform uses**, in the README, the dashboards and any published output that shows this data:

> Disaster alert data: GDACS (Global Disaster Alert and Coordination System), a cooperation framework of UN OCHA/UNOSAT
> and the European Commission (JRC and ECHO). © European Union, CC BY 4.0. Modifications: records are parsed,
> normalized, deduplicated and joined with other sources by this project; alert levels shown are the source's own.

Consequences for the platform: credit GDACS and the European Union wherever the data is shown, state that the values
were modified by this project, mark derived values as derived, and never present a GDACS-derived alert as an official
warning.

---

## SaaS / Database Source — Supabase PostgreSQL via Fivetran

| Property | Value |
|----------|-------|
| **Source Name** | `macro_watchlist_db` |
| **Mode** | Managed sync |
| **Type** | Operational PostgreSQL database |
| **Owner/Provider** | Supabase |
| **Database** | Supabase PostgreSQL (via session pooler) |
| **Fivetran Connector** | PostgreSQL |
| **Authentication** | Database credentials (provided later through approved secret mechanism) |
| **Sync Frequency** | Daily (or on-demand via Airflow trigger) |
| **Expected Volume (per sync)** | Under 1,000 rows total across all tables |
| **Data Grain** | One row per entity (`watch_region`, `alert_rule`) |
| **Destination** | Databricks: `dwh_dev.raw_fivetran.<table>` (Fivetran destination schema prefix to be confirmed in P8) |
| **Status** | Selected |
| **Notes** | Re-scoped by ADR-012 (Proposed): the tables are `watch_region` and `alert_rule`, replacing the earlier `watchlist_country`, `watchlist_indicator` and old `alert_rule`. They hold reference data for the Gold alert evaluation, not copies of the public feeds. Until P8 the producers read static configuration from the repository. Fivetran is optional (D-001); if the Databricks destination is unavailable or cost-prohibitive on the plan, P8 is formally skipped with a reason. Security: TLS, dedicated read-only Fivetran database user, no credentials in Git, credentials stored through the approved secret mechanism. Supabase project created manually, outside AWS Terraform; the AWS persistent stack only holds the secret container. Session pooler connection, Query-Based sync with xmin cursor (exact cursor to verify in P8). See ADR-007 and ADR-012. |

---

## Retired Sources

Retained here for history. Any ingestion code for them still in the repository will be removed in a later chore, after the shared ingestion core is generalised.

| Source | Former Role | Retired | Reason |
|--------|-------------|---------|--------|
| `world_bank_indicators` | API 1 (macro indicators, batch) | 2026-11-06 | Project re-scoped to Earth monitoring; macro questions retired |
| `fred_economic_series` | API 2 (macro series, batch) | 2026-11-06 | Project re-scoped to Earth monitoring; macro questions retired |

---

## Source Selection Criteria

1. **Business questions first**: sources must answer the questions in `docs/business-questions.md`
2. **Real data**: no synthetic or mock APIs in the production pipeline
3. **Mode variety**: the set must exercise streaming, polling, batch and managed sync
4. **Auth variety**: at least one source must exercise API-key handling through Secrets Manager
5. **Volume**: portfolio-scale (thousands to low millions of records per run), except where ADR-011 explicitly allows more
6. **Accessibility**: publicly accessible or a free tier that supports a demo
7. **Licence**: terms must allow the use the project makes of the data; recorded per source in its spike

---

## Decision Log

| Date | Source | Previous Status | New Status | Decision Maker | Notes |
|------|--------|-----------------|------------|----------------|-------|
| 2026-09-29 | World Bank Indicators | Not selected | Selected | Afonso | Approved for BQ-001, BQ-003 |
| 2026-09-29 | FRED Economic Series | Not selected | Selected | Afonso | Approved for BQ-002 |
| 2026-09-29 | Amazon RDS PostgreSQL (macro_watchlist_db) | Not selected | Selected | Afonso | Approved for BQ-001, BQ-003; Fivetran path |
| 2026-10-13 | Amazon RDS PostgreSQL -> Supabase PostgreSQL (macro_watchlist_db) | Selected (RDS) | Selected (Supabase) | Afonso | RDS -> Supabase, ADR-007 supersedes ADR-005 |
| 2026-11-06 | EMSC (earthquakes) | Not selected | Selected | Afonso | Streaming; BQ-001 |
| 2026-11-06 | AISstream (vessel positions) | Not selected | Selected | Afonso | Streaming; BQ-001, BQ-002, BQ-005 |
| 2026-11-06 | NASA FIRMS (active fires) | Not selected | Selected | Afonso | Batch; BQ-004 |
| 2026-11-06 | USGS Water Data (river gauges) | Not selected | Selected | Afonso | Polling; BQ-003 |
| 2026-11-06 | NOAA (ocean buoys) | Not selected | Selected | Afonso | Polling; BQ-002 |
| 2026-11-06 | GDACS (disaster alerts) | Not selected | Selected | Afonso | Polling; BQ-005 |
| 2026-11-06 | Supabase PostgreSQL (macro_watchlist_db) | Selected | Selected (re-scoped) | Afonso | Tables `watch_region`, `alert_rule`; ADR-012 amends ADR-007 |
| 2026-11-06 | World Bank Indicators | Selected | Retired | Afonso | Project re-scoped to Earth monitoring |
| 2026-11-06 | FRED Economic Series | Selected | Retired | Afonso | Project re-scoped to Earth monitoring |
