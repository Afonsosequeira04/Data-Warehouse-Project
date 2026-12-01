# GDACS disaster alerts fixtures

Real payloads captured during the P4c spike on 2026-11-18. Nothing here is synthetic. The only edits are removing
items or features from a collection, as noted per file, plus a re-serialisation of the trimmed API JSON; the RSS
item text and the event-detail JSON are byte-exact as received.

Source: GDACS (Global Disaster Alert and Coordination System), a joint framework of UN OCHA/UNOSAT and the
European Commission (JRC and ECHO).

- Alert feed (RSS 2.0): `https://www.gdacs.org/xml/rss.xml`
- Event list API: `https://www.gdacs.org/gdacsapi/api/events/geteventlist/SEARCH`
- Event detail API: `https://www.gdacs.org/gdacsapi/api/events/geteventdata?eventtype=<TYPE>&eventid=<ID>`
- Episode detail API: `https://www.gdacs.org/gdacsapi/api/events/getepisodedata?eventtype=<TYPE>&eventid=<ID>&episodeid=<EP>`

No credential is involved, so nothing had to be redacted.

## Observed feed shapes

RSS (`application/xml`):

- Channel metadata: `title`, `link`, `copyright` (`public domain`), `description`, `pubDate`, `atom:link`, plus
  three build comments: `<!--Records number N-->`, `<!--Start ...-->`, `<!--End ...-->`. `Records number` equalled
  the item count in both captures (291 on 2026-11-12, 235 on 2026-11-18).
- One `<item>` per event: 235 items, 235 distinct `gdacs:eventid`. `guid` is `<eventtype><eventid>` (for example
  `EQ1576618`) and is not a permalink.
- Item fields: `title`, `description`, `enclosure` (image), `link`, `pubDate`, `gdacs:dateadded`,
  `gdacs:datemodified`, `gdacs:iscurrent`, `gdacs:fromdate`, `gdacs:todate`, `gdacs:durationinweek`, `gdacs:year`,
  `dc:subject` (event type plus an alert-level digit: `1` Green, `2` Orange in this capture, for example `WF1`),
  `guid`, `geo:Point`, `gdacs:bbox`, `georss:point`, `gdacs:cap`, `gdacs:icon`, `gdacs:version`,
  `gdacs:eventtype`, `gdacs:alertlevel`, `gdacs:alertscore`, `gdacs:episodealertlevel`,
  `gdacs:episodealertscore`, `gdacs:eventname`, `gdacs:eventid`, `gdacs:episodeid`, `gdacs:calculationtype`,
  `gdacs:severity` (with `unit` and `value` attributes), `gdacs:population`, `gdacs:vulnerability`, `gdacs:iso3`,
  `gdacs:country`, `gdacs:glide`, `gdacs:mapimage`, `gdacs:maplink`, `gdacs:gtsimage`, `gdacs:gtslink`, and a
  `gdacs:resources` block.
- In the main feed that `gdacs:resources` block contains a single entry, `event_rss`, in all 235 items. The richer
  resource list (`jsonEvent`, `eventdatabyapi`, `episode_data`, `cap_link`, `dynamic_map_event`, `impact_data`, ...)
  appears in the per-event file it points to, `datareport/resources/<TYPE>/<eventid>/rss_<eventid>.xml`.
- Event types seen: `EQ` earthquake, `TC` tropical cyclone, `FL` flood, `WF` wildfire, `DR` drought, `VO` volcano.
- Alert levels: `Green`, `Orange`, `Red`. At capture the feed held 230 Green, 5 Orange and no Red.
- Ordering is roughly newest `gdacs:datemodified` first but is **not** strictly sorted (the sequence goes backwards
  120 times across 235 items), so item order must not be relied on.

API (`application/json`), GeoJSON `FeatureCollection` with `type`, `features`, `bbox`:

- `geteventlist/SEARCH` with no parameters returned 83 features, all Orange (67) or Red (16). It does not return
  Green events unless `alertlevel` names them.
- Accepted query parameters observed working: `eventlist` (comma separated, for example `EQ,TC`), `alertlevel`
  (comma separated, `Green,Orange,Red`), `fromdate` and `todate` (`YYYY-MM-DD`).
- The response is **capped at 100 features and does not paginate**: `limit`, `page` and `offset` were all ignored
  (the same first and last `eventid` came back, and `page=2` repeated page 1).
- Feature `properties` add fields the RSS does not have: `Class`, `affectedcountries`, `countryonland`,
  `severitydata`, `source`, `sourceid`, `istemporary`, `polygonlabel`, and a `url` object.

## Files

| File | Bytes | What it is |
|---|---|---|
| `rss_3items.xml` | 10 994 | The real feed with the first three items kept (two Green earthquakes, each already revised once with `version` 1, and the Orange tropical cyclone with six episodes), byte-exact including the UTF-8 BOM and the CRLF line endings; the channel header and closing tags are the original ones. md5 `fcb9b0a81e3be3d9f52d23cdde2acdfa` |
| `api_search_2events.json` | 6 015 | `geteventlist/SEARCH` response trimmed to its first two features (Orange tropical cyclone and Orange drought), re-serialised with `json.dumps(indent=2)` after the trim. md5 `7418a07de9438f71afed2d3b1b60dc3f` |
| `api_eventdata_tc1001351.json` | 13 937 | `geteventdata?eventtype=TC&eventid=1001351`, byte-exact, containing the `episodes` array with six entries. md5 `d3145eaa6387597b09f4dcb5dd0a9533` |

The RSS `<!--Records number 235-->` and `<!--Start/End-->` comments describe the untrimmed feed of 235 items, not the
three kept here. That mismatch is expected and is why the fixture is not a valid "count" reference.

## How an event update appears (evidence)

An event is not rewritten in place with a new identity: it keeps `eventtype` and `eventid`, and an update shows up
as a new `episodeid`, a higher `gdacs:version` and a later `gdacs:datemodified`.

Tropical cyclone `AKVAN-26`, `TC` / `1001351`, captured 2026-11-18:

- RSS item: `gdacs:version` 6, `gdacs:episodeid` 6, `gdacs:episodealertlevel` Orange, `gdacs:dateadded`
  2026-11-16T20:06:39Z (unchanged since the event was created), `gdacs:datemodified` 2026-11-18T01:51:24Z.
- `geteventdata` for the same event lists `episodes` with six entries, from `episodeid=1` to `episodeid=6`, each a
  `getepisodedata` link. The current `episodeid` is 6.
- The same event was returned by both the RSS and the API with the same `episodeid`, so the two channels agree on
  the current episode while differing in coverage.

Earthquake `1577901`, captured 2026-11-18: `gdacs:version` 1, `gdacs:dateadded` 2026-11-18T02:22:56Z,
`gdacs:datemodified` 2026-11-18T02:42:22Z, and `geteventdata` lists two episodes. So a revision arrives within
minutes of creation and the event record counts them in `version`.

Consequence for the pipeline: identity is (`eventtype`, `eventid`, `episodeid`) and `version`/`datemodified` say
which copy is newest. `gdacs:dateadded` is the event creation time and must not be used to detect updates.

## Measured volume (2026-11-18)

| Measure | Value |
|---|---|
| RSS body | 719 465 bytes, 235 items, about 3.1 KB per item |
| RSS date window | `gdacs:datemodified` from 2026-11-14T18:18:44Z to 2026-11-18T02:42:22Z (about four days) |
| Previous capture (2026-11-12) | 889 669 bytes, 291 items, `datemodified` 2026-11-08 to 2026-11-12 (also about four days) |
| API list, default | 120 273 bytes, 83 features (Orange and Red only) |
| API list, `alertlevel=Green,Orange,Red` | 100 features, the cap |

The RSS is therefore a rolling window of recently modified events, not a catalogue and not a fixed record count:
the item count follows how many events were touched in the last few days.

## Refresh and caching (measured)

- Two builds were observed on 2026-11-18: `<!--Start-->` 02:45:03 GMT (file `Last-Modified` 02:45:54) and
  `<!--Start-->` 03:05:01 GMT (file `Last-Modified` 03:06:16), 20 minutes apart and each taking 50-75 seconds to
  appear. Two observations establish the gap between those two builds only; they do not establish a fixed cycle, and
  the feed must be treated as "rebuilt every few minutes, exact cycle unknown".
- A second measurement on 2026-11-28 (22 samples at 60-second intervals, 14:04:49Z-14:26:16Z) saw three rebuilds at
  14:05:52Z, 14:16:09Z and 14:26:16Z, about 10 minutes apart, with HTTP 304 in between. Only the 14:16 build changed
  content (170 to 172 items, 521 127 to 527 275 bytes) and `max(datemodified)` stayed at
  `Wed, 25 Nov 2026 20:24:57 GMT` across all three, so neither the build time nor the maximum `datemodified` can
  stand in for "the content changed". The two measurements (20 minutes and 10 minutes apart) do not establish a
  fixed cycle; they show that the interval itself varies, which is why the producer compares per-item state and not
  the feed timestamps.
- A ten-sample window at 60-second intervals (02:52:07Z-03:01:16Z) saw no rebuild at all: identical body, same
  `pubDate` and same `Records number` in all ten samples. That is consistent with a build interval longer than nine
  minutes, and inconsistent with a rebuild on every poll.
- The two observed builds (02:45 and 03:05) were byte-identical except for the four build timestamps
  (`<!--Start-->`, its duplicate, `<pubDate>` and `<!--End-->`): same 235 items, same `version`, `episodeid` and
  `datemodified` per event, same 719 465 bytes. The feed is therefore regenerated whether or not an event changed,
  so `pubDate` alone says nothing about new content and the per-item triple is what must be compared.
- It answers conditional requests: `If-None-Match` with the current `ETag` returned HTTP 304 with a zero-length
  body, so a poll that lands inside an unchanged build costs headers only, not 719 KB.

## History and backfill (what exists, what does not)

- There is no bulk historical endpoint. `geteventlist/SEARCH` is capped at 100 features with no pagination, and
  `fromdate`/`todate` select events whose period overlaps the window, so long-running droughts and floods match
  almost any window. A request for 2020-01-01..2020-02-01 returned 100 features, the cap, including events whose
  `fromdate` is in 2018, and a request for 2026-10-01..2026-11-01 also returned exactly 100.
- Per-event history does exist: `geteventdata` lists every episode of one event and `getepisodedata` returns one
  episode; the CAP archive link (`cap.aspx?profile=archive&eventid=...&eventtype=...`) and the per-event resources
  (`jsonEvent`, `eventdatabyapi`, `episode_data`, `cap_link`) are per event, not per time range.
- Practical conclusion: the producer streams the feed continuously and backfill is limited to the events still in
  the RSS window. Enumerating older events would need per-event identifiers from somewhere else, which the spike
  did not find.

## Reuse

These files exist to test shape handling: XML namespaced parsing, one item per event, Green/Orange alert levels, the
`version`/`episodeid`/`datemodified` triple, the RSS `gdacs:resources` block, the GeoJSON API shape with its
`severitydata` object, and the `episodes` array. Do not use them to size the Kinesis stream or as a record-count
reference.
