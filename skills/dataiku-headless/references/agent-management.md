---
name: agent-management
description: Choose a workflow for finding agents, setting up or investigating monitoring, managing alerts, or reviewing risk assessments.
---

# Agent Management

Agent Management tracks agents across Dataiku and other providers. A **platform**
connects it to a provider environment. Agent records describe ownership, source,
management state and monitoring capabilities.

Monitoring collects telemetry or tests endpoints; alert rules evaluate those
observations. Risk assessments record risks, controls, evidence and signoff.

| What do you want to do? | Guide |
| --- | --- |
| Find an agent or owner, connect a platform, edit metadata, or disable a remote agent | [Inventory and platforms](./agent-management/inventory.md) |
| Set up monitoring, investigate missing telemetry, inspect uptime, or compare metrics | [Monitoring](./agent-management/monitoring.md) |
| Investigate an alert, configure a rule, or acknowledge or close an occurrence | [Alerts](./agent-management/alerts.md) |
| Review portfolio exposure, update an agent's ratings, or record signoff | [Risk](./agent-management/risk.md) |

## Select the instance and workflow

Select an `agent-management` profile and check `get_current_instance`. For connection
problems, use the [setup guide](../../dataiku-headless-setup/SKILL.md).
Search with `domain="agent-management"` through the [shared operation interface](./operations.md).
The task guides use short names: pass `agent-management.search_agents`, for
example, as the operation ID. Use `describe_operation` for the current schema;
examples contain placeholders to replace with discovered values.

For building or modifying a project-level Dataiku agent, use the
[agents guide](./agents.md) on Design.
