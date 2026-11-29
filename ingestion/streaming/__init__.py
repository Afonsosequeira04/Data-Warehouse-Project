"""Always-on ingestion producers (P4c).

One module per source: ``emsc``, ``usgs_water``, ``noaa_buoys`` and ``gdacs``.
They share only the message envelope, the publication boundary, the
configuration loader and the polling loop. Parsing, identity rules and change
detection stay in the module that owns the source, so a change to one source
cannot break another.

Nothing here talks to AWS: the producers are handed a ``Publisher`` and a
``RejectionWriter``, and this package ships the in-memory implementations used
by the tests. The Kinesis and quarantine implementations arrive with the ECS
runtime.
"""
