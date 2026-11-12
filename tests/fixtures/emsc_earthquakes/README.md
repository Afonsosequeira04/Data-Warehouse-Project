# EMSC earthquakes fixtures

Real payloads captured during the P4c spike on 2026-11-12. Nothing here is synthetic and nothing was edited by
hand: every file is byte-exact as received. Coordinates, magnitudes and identifiers are whatever the source
returned during the capture window; they are not a curated sample.

Source: EMSC-CSEM SeismicPortal.

- Real-time notifications: `wss://www.seismicportal.eu/standing_order/websocket` (SockJS alternative:
  `https://www.seismicportal.eu/standing_order`)
- Backfill / history: `https://www.seismicportal.eu/fdsnws/event/1/query` (FDSN WS-EVENT)

No credential, key or token is involved, so nothing had to be redacted.

## Observed WebSocket format

- One JSON text frame per event change. The frame is valid JSON but not uniformly pretty-printed: the server
  writes `{"action":"<action>","data":{` and then a pretty-printed GeoJSON `Feature` body. There is no trailing
  newline. A frame is 555-572 bytes in the samples below.
- Top-level keys are exactly `action` and `data`. `action` was observed as `create` and `update`.
- `data` is a GeoJSON `Feature` with `type`, `geometry` (`Point`, coordinates are `[lon, lat, depth_km]`) and
  `id`. `id` equals `properties.unid`.
- `properties` keys observed, all present in every sample: `source_id`, `source_catalog`, `lastupdate`, `time`,
  `flynn_region`, `lat`, `lon`, `depth`, `evtype`, `auth`, `mag`, `magtype`, `unid`.
- Depth is a negative number in `geometry.coordinates[2]` and a positive number in `properties.depth`
  (kilometres).
- On connect the server sends nothing: there is no backlog and no replay of recent events. The first frame in
  the 900-second capture arrived after 84 seconds.
- The server sends no heartbeat frame. The official Python sample uses a 15-second client ping
  (`ping_interval=15`); the capture used the same interval and the connection stayed open for the full 900
  seconds.

## Files

| File | Bytes | What it is |
|---|---|---|
| `ws_create_20261112_0000111.json` | 564 | `action=create` frame, byte-exact, md5 `ea2abacba7b2c8b7cfd8b47faf195ae2` |
| `ws_update_20261102_0000194.json` | 572 | `action=update` frame for an event ten days old, showing that late revisions arrive, md5 `c20c3c953e84007092bde6c80f69de72` |
| `ws_revision_20261112_0000085_a.json` | 560 | First revision of one event (`auth` `PGI-NRI`), md5 `0fce830e375dd1690563f617235224e5` |
| `ws_revision_20261112_0000085_b.json` | 555 | Second revision of the same `unid` three seconds later (`auth` `EMSC`, different `lastupdate` and sub-second `time`), md5 `26d67724d877ade507387014513c4913` |
| `fdsn_backfill_2events.json` | 1159 | FDSN `format=json` response, two events, byte-exact, md5 `24bb53056d2b5943b9eacd3a05a51a45` |

The two revision files are the same event: they differ in `lastupdate`, in the sub-second part of `time` and in
`auth`. They are the evidence that one event produces several messages and that `unid` alone is not a unique
key.

## Measured volume (2026-11-12)

WebSocket capture 2026-11-12T09:46Z-10:01Z (900.1 s), same machine, no filter:

- 6 frames: 4 `create`, 2 `update` (two of them the successive revisions above)
- 24 frames/hour in that window
- frame size 555-572 bytes, so well under 1 MB/day at this rate

FDSN counts for the same source, requested from the same service:

| Query | Result |
|---|---|
| `starttime=2026-11-11&endtime=2026-11-12` | 441 events |
| same window, `minmagnitude=4.5` | 26 events |
| `starttime=2026-10-01&endtime=2026-11-01` | 13 366 events |
| earliest event (`orderby=time-asc`) | 1998-01-01 |

A single request returns at most 20 000 events (the documented default `limit`); a wider window returns
exactly 20 000 rows, so history must be paged with `offset`.

## Reuse

These files exist to test shape handling and not volume: frame parsing, the `create`/`update` actions, the
`properties` schema, the depth sign difference between `geometry` and `properties`, the multi-revision case that
forces an `(unid, lastupdate)` key, and the FDSN backfill shape. Do not use them to size the Kinesis stream.
