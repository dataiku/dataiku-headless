---
name: govern-time-series
description: Record, inspect, and remove timestamped measurements for a governed item.
---

# Time series

Use a time series to track a measurement, such as a model metric across
evaluations. Store its ID in the artifact’s time series field.
[Govern field types](https://doc.dataiku.com/dss/latest/governance/blueprint-designer/blueprint-version-design.html)

To show a series on an artifact page, define a stored field in its
[blueprint version](./blueprints.md#edit-a-draft) with `fieldType: TIME_SERIES`
and `sourceType: STORE`. Set `xLabel` and `yLabel` for the axes. In the view
used by the artifact tab, add a `time-series-field` component with the same
`fieldId` and `detailed: true` for the detailed display.

- **Record measurements.** `create_time_series` returns a `time_series_id`.
  Supply datapoints to `push_time_series_values` with timestamps in epoch
  milliseconds and a JSON value for each measurement. Existing timestamps are preserved unless `upsert: true`.
- **Read measurements.** Give `get_time_series_values` the returned ID and optional
  `min_timestamp` or `max_timestamp`. A datapoint is an object such as
  `{"timestamp":1000,"value":1.5}`. [Time series SDK examples](https://developer.dataiku.com/latest/concepts-and-examples/govern/govern-artifacts/govern-time-series.html)
- **Remove measurements.** Pass a timestamp range to `delete_time_series_values`,
  or explicitly set `delete_all: true` to clear the series. The series object
  remains. Read the affected interval before and after deletion and check the
  boundary timestamps on the target version. On Govern 15.0.1, both range endpoints were excluded from reads and deletions.
