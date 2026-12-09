---
name: agent-management-alerts
description: Investigate alert evidence, choose and configure a rule, and distinguish acknowledgement, recovery and closure.
---

# Investigate and configure alerts

An alert configuration is a rule. Evaluation checks its subject, such as a metric
window or linked agent review. A triggered alert is an occurrence with its own
history and acknowledgement.

## Investigate an alert

1. Identify the affected agent or platform and requested time window. Search with
   `search_triggered_alerts`. Omitted `states` returns active, unacknowledged alerts;
   use `OPEN` to include acknowledged occurrences that remain open. To investigate
   history, request both `OPEN` and `CLOSED`. Narrow filters if `has_more` is true;
   this search does not expose a next-page cursor.
2. Use `get_triggered_alert` and `get_triggered_alert_history` for the selected ID.
   Inspect `loc` for the target, configuration origin and subject. Compare opening
   evidence with later observations. Metric evidence identifies the evaluated
   window; review evidence identifies the eligible review result. AI-generated
   alerts may have no opening evidence.
3. Read `list_applicable_alert_configurations` for the agent. It includes inherited
   rules, their locations and latest evaluations. Read an editable rule through
   `get_alert_configuration` at its owning global/platform/agent scope. Existing
   scope-level rules can be inspected through applicable configurations but must
   be edited in the UI.
4. Compare `observedStatus` and `unknownReason` with the alert's recorded severity.
   Severity retains the last breach severity; `UNKNOWN` means current evidence
   is unavailable.
5. Follow the [monitoring investigation](./monitoring.md#why-are-metrics-missing)
   when the observation is missing or stale. Report the triggering evidence,
   present condition, acknowledgement and unresolved questions separately.

Include acknowledged open critical alerts with
`agent-management.search_triggered_alerts`:

```json
{
  "agent_filter": {"platform_ids": ["<discovered platform ID>"]},
  "states": ["OPEN"],
  "severities": ["CRITICAL"],
  "limit": 100
}
```

## Choose a rule and its scope

Establish the condition, affected agents, measurement unit and urgency.
Read applicable rules to avoid duplication. Global, platform, scope and agent
rules apply independently; local rules do not override inherited rules.

Discover the metric on the selected agents before configuring it. Use a bucket
size suited to the decision and data. Review alerts require an already-linked
review; this interface does not create reviews.

| User's intended condition | `policy.detection` | Key choices in `policy.parameters` |
| --- | --- | --- |
| A value crosses a fixed limit | `thresholds` | `warning`, `critical`, `breach_direction` in the metric's unit. |
| The limit must be breached repeatedly | `sustained_thresholds` | Thresholds plus `warning_breaches` and `critical_breaches` in consecutive buckets. |
| A combined window crosses a limit | `multi_bucket_aggregate_thresholds` | Thresholds and `buckets`; metric support determines the aggregate. |
| Values change relative to an earlier period | `historical_change` | Percentage thresholds, baseline/recent bucket counts and change direction. |

Historical-change thresholds are relative percentages, not percentage points.
Totals compare totals even across unequal periods; missing observations remain
unavailable. Use fixed thresholds for absolute operational limits.

Choose recovery behavior separately: immediate closure on recovery, sustained
healthy buckets, hysteresis or manual closure. `policy.auto_close` contains `mode`
and any `healthy_buckets` or `recovery_threshold` needed for that choice. Set
`require_acknowledgement` when human acknowledgement is required before automatic
closure. Establish thresholds and acknowledgement requirements with the user.

## Create or edit a configuration

For a user-chosen daily warning threshold of 100, use
`agent-management.create_alert_configuration` with a bucket-compatible metric:

```json
{
  "scope": {
    "level": "agent",
    "platform_id": "<discovered platform ID>",
    "agent_id": "<discovered agent ID>"
  },
  "name": "Daily limit",
  "type": "metric",
  "metric_id": "<discovered metric ID in the intended unit>",
  "bucket": "DAY",
  "policy": {
    "detection": "thresholds",
    "parameters": {"warning": 100, "breach_direction": "AT_OR_ABOVE"}
  }
}
```

Read the returned ID with `get_alert_configuration` at the same scope. Verify
subject, thresholds, window, enablement and recovery behavior. Read before editing
with `update_alert_configuration`: supplied top-level fields, including nested
objects, are replacements. Preserve unrelated settings. A new metric or review
requires a new rule. AI-alert configuration requires the UI.

If saving fails, re-read the configuration at the same scope and compare the
requested fields with the current settings. The error may not identify a conflict,
and the write may have succeeded. If the requested values are present, verify
the result without resubmitting. Otherwise, reassess the edit against the current
configuration before retrying. Alert updates do not take `expected_revision`;
the SDK checks for concurrent changes during each update.

## Acknowledge or close an occurrence

`acknowledge_alert` records awareness; the occurrence can remain open until recovery.
`close_alert` manually closes it without changing the observed condition or
acknowledgement. For metric and review alerts, a healthy observation is required
before the configuration can open another occurrence for that agent; closing an
unresolved problem can therefore suppress a new occurrence. Read details back
after either action.

## Request evaluation

Use `evaluate_alerts` when evaluation is requested. Select the agent filter
explicitly; evaluating all writable agents requires `scope="all_writable_agents"`.
Use `favorites: true` in the filter for favorites or `favorites: false` for non-favorites.
The usual `DUE` mode processes pending intervals. Forced modes invalidate affected
historical occurrences and can create replacements with new IDs and no inherited
acknowledgements.

`queued_agent_count` counts selected agents, not new alerts or completed work.
Inspect subsequent rule evaluations and occurrences. There is no pollable task
handle: use **Alerting > Activity > Operations/Logs** for progress and diagnostics,
not `list_operations`.

[Alert configurations](https://developer.dataiku.com/latest/concepts-and-examples/agent-management/alerts/configurations.html) ·
[Triggered alerts](https://developer.dataiku.com/latest/concepts-and-examples/agent-management/alerts/triggered-alerts.html)
