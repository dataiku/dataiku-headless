---
name: general-settings
description: Inspect Dataiku global tags, container execution, and Spark configurations from General Settings.
---

# General Settings

Use this guide to inspect instance-level global tags, container execution, and Spark configurations on Design or Automation nodes. These tools require global administrator credentials and are read-only direct MCP tools.

If the caller lacks administrator access, ask an administrator for the exact configuration names; do not invent names or bypass the inspection tools' access requirements. These tools expose configuration references and redacted operational details; they do not create, update, or delete General Settings.

## Container Execution

Use `list_container_exec_configs` to discover container execution configuration names and their workload/access settings. Use `include_details=true` when runtime resources, namespaces, image build configuration, or execution properties are needed.

To set code-environment container image targets, follow [Code Environments](./code-environments.md).

## Spark Configurations

Use `list_spark_configs` to discover all named Spark configurations. Check `managed_kubernetes` before using one as a Spark Kubernetes code-environment image target. Use `include_details=true` when runtime resources, namespaces, image build configuration, Spark properties, or credential modes are needed.

To set code-environment Spark Kubernetes image targets, follow [Code Environments](./code-environments.md).

## Global Tags

Use `list_global_tags` to read the global tag definitions from General Settings. The `global_tag_categories` table has columns `name`, `applies_to` (Dataiku object types), and `tags` (name/color pairs). Empty categories are retained; an instance without configured categories returns an empty table.

Missing or null `appliesTo` is returned as `applies_to: null` (unspecified), distinct from an explicit `[]`. Do not interpret `null` as applying to no object types; the category creation API defaults omitted applicability to all available types.
