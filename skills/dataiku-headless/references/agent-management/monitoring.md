---
name: agent-management-monitoring
description: Set up monitoring, investigate missing observations or collection failures, query metrics, and follow background work.
---

# Monitor an agent and investigate missing data

Monitoring needs storage resources and access to source telemetry. Interaction
logs and separate platform metrics supply different observations. Uptime tests
actively invoke an endpoint and measure that interaction, not overall answer quality.

## Why are metrics missing?

1. Find the agent through the [inventory guide](./inventory.md). Establish which
   metric and time interval the user expects. Inspect `get_agent` capabilities:
   `logFetch`, `operationalMetricsFetch` and `uptimeTest` identify supported actions.
   For an OpenTelemetry Receiver, investigate the telemetry sender instead of
   requesting a remote log fetch.
2. Read `get_agent_settings` for monitoring configuration and `get_platform_settings`
   for schedules and defaults, including agent log-fetch and operational-metric
   flags. If access is denied, report that configuration could not be checked.
3. Use `list_operations` filtered to the platform and agent, relevant time window
   and operation type. Compare queued, start and end timestamps with the gap.
   Inspect the matching task's status and result.
4. Call `get_available_metric_ids` for that agent selection. The response describes
   supported queries for the selection, not the presence of stored observations.
5. Query the relevant stored values as described below.
6. If the exposed status and results do not explain the failure, direct the user
   to the agent or platform **Activity > Logs** page. These are collection
   diagnostics, separate from the remote interaction data being collected. This
   MCP interface does not return raw diagnostic logs or the SDK's full agent status.

Distinguish unsupported metrics, missing observations, failed collection and a
measured breach. Missing data is not zero activity or proof of health; collection
failure is not proof the source agent is down. Report the metric, interval, last
collection outcome and remaining uncertainty.

## Retrieve and compare metrics

Use the discovered metric's query flags to choose the operation:

| Evidence needed | Operation and interpretation |
| --- | --- |
| Stored individual observations | `get_metric_time_series` when `supportsTimeSeries` is true. |
| Aggregated values by hour/day/week/month | `get_metric_buckets` when `supportsBuckets` is true. |
| Latest stored observations | Time-series request with `latest_only=true` and no time bounds. Latest does not mean recent. |
| Active test history | `get_uptime_results` for one agent; relate it to the configured test. |

Query a bucket-compatible metric with `agent-management.get_metric_buckets`.
Replace this example's 2026-01-01 UTC interval with the requested dates:

```json
{
  "metrics": ["<metric ID from get_available_metric_ids>"],
  "agent_filter": {
    "platform_ids": ["<discovered platform ID>"],
    "agent_ids": ["<discovered agent ID>"]
  },
  "bucket": "DAY",
  "from_time": 1767225600000,
  "to_time": 1767312000000
}
```

Time bounds are epoch milliseconds, with an inclusive start and exclusive end.
Time-series queries require a start unless requesting latest values. Use the same
interval, metric definition and bucket size when comparing agents or periods.
Use `get_settings` for timezone and week boundaries when calendar buckets matter.
Keep timelines separate and nulls distinct from zero. Use a metric-appropriate
aggregation for percentages and percentiles. State whether observations cover
the requested interval.

## Set up monitoring

Inspect the agent's capabilities, existing resources and platform defaults first.
`setup_monitoring` needs agent administration rights and access to the existing
project and storage connection. Use inspected platform defaults or existing names.

Set `run_first_fetch=true` only when initial collection is requested. Set
`include_in_uptime_tests=true` only when the user wants active invocation tests.
Both default to false. Check `configuredAgentIds` and `warnings` for incomplete setup.

Verify settings, follow resulting background work, then query the intended metric.
Change platform scheduling with `update_platform_settings`; per-agent scheduled-fetch
flags require the UI.

For a requested one-off collection, use `start_fetch_logs` or
`start_fetch_platform_operational_metrics` only when the corresponding capability
is available and resources are configured. Follow the task before querying new
observations. Before `start_uptime_test`, establish the test question, invocation
access and participation settings.

## Follow background work

Scans, fetches, uptime tests and remote activation return a platform ID, operation
ID and sometimes an agent ID. Keep them on the same instance. Use that scope with
`get_operation_status` and `get_operation_result`.

`QUEUED` and `RUNNING` are pending. `FINISHED`, `FINISHED_WITH_WARNINGS`, `FAILED`
and `ABORTED` are terminal; inspect warnings and results even after completion.
Queued tasks may have a zero start timestamp and no running future. Inspect
`list_operations` before retrying an uncertain submission. When `has_more` is true,
narrow history filters; there is no next-page cursor.

`abort_operation` requests cancellation. Inspect final status afterward, then
verify the task's actual effect: discovered inventory, collected values or remote
activation state. For alert evaluation, see [alerts](./alerts.md#request-evaluation).

[Monitoring setup](https://developer.dataiku.com/latest/concepts-and-examples/agent-management/monitoring/setup.html) ·
[Background tasks](https://developer.dataiku.com/latest/concepts-and-examples/agent-management/operations.html)
