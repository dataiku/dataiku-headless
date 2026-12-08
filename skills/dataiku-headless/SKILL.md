---
name: dataiku-headless
description: Use for Dataiku tasks including projects, flows, datasets, recipes, jobs, machine learning, agents, deployments, Govern, and Cobuild conversations. Choose the right reference guide, inspect state first, route project changes through Cobuild by default, and validate results after execution.
---

# Dataiku Headless

## When the server shows only `search` and `execute`

You are in code mode. If your host defers tools, load those two once (Claude Code example: `select:mcp__dataiku__search,mcp__dataiku__execute`). Find every tool a guide names with Dataiku `search`, never with the host's tool search. Batch exact names, for example `list_projects list_recipes`. Call `search` with `{query}` and `execute` with `{code, access}`. To verify SQL query recipes in a named project, substitute the requested name and run:

```python
execute(access="read", code="""
target = "PROJECT_NAME"
found = await call_tool("list_projects", {"search": target})
keys = [p["projectKey"] for p in found["projects"] if target in (p["name"], p["projectKey"])]
if len(keys) != 1:
    return {"matching_keys": keys}
recipes = await call_tool("list_recipes", {"project_key": keys[0]})
return {"project_key": keys[0], "recipes": [r["name"] for r in recipes if r["type"] == "sql_query"]}
""")
```

Use `execute(access="write", code=...)` for one authorized write, including `start_cobuild_conversation`. Return its IDs. Scripts cannot call `switch_instance`. Where a guide says to switch, pass the profile name as `execute(..., instance=NAME)`. Deployer and Govern operation IDs such as `govern.get_artifact` are `operation_id` arguments, not tools. Search `deployer`, `govern` or an exact ID for its route. See the [code mode guide](./references/code-mode.md) for decoded shapes, operations and error recovery.

Start by identifying the configured instance type. The default project workflow is for Design. Inspect before acting, use Cobuild for project construction, and verify results.

## Instance Types

| Configured type | Purpose | Headless workflow |
| --- | --- | --- |
| `design` | Development environment for building projects, pipelines, models, applications and agents. | Use the Design workflow below; project construction goes through Cobuild. |
| `automation` | Production environment for running deployed project bundles, schedules and monitoring. | Inspect and execute existing assets; return to Design for project edits. |
| `deployer` | Control plane for deploying published project bundles and API service versions. | Use [Deployer operations](./references/deployer.md). |
| `govern` | Governance and sign-off workflows for analytics, models and agents. | Use [Govern operations](./references/govern.md). |
| `agent-management` | Agent inventory, monitoring and risk management. | Instance controls only; product support is deferred. |

The configured instance type controls which tools are allowed; it does not establish available features or permissions. Use `list_instances` and `get_current_instance` first.

## Shared Operating Rules

1. If the user asks to install, set up, connect, or repair Dataiku Headless, or its MCP tools are unavailable just after installation, read `../dataiku-headless-setup/SKILL.md`. Choose either local stdio or customer-managed HTTP setup and never enable both.
2. Ensure an instance is configured before instance operations. In local stdio mode, if `get_current_instance` errors or `list_instances` is empty, run `configure_instance` first. In HTTP mode, use `list_instances` then `switch_instance`; the instance catalog is platform-managed. Keep the reported `dataiku_version` in context for version-sensitive requests. The required `instance_type` selects dispatch policy; follow the instance-type table rather than applying the Design workflow to every node.
3. Discover project keys and object identifiers through tools; do not invent them.
4. Read before write. Inspect the current object, flow context, jobs, or run history before changing anything.
5. Treat the matching reference guide as the source of truth for object-specific concepts, inspection steps, and required references.
6. Route in-project asset creation and modification through `./references/cobuild.md` unless the matching guide documents a narrow direct exception.
7. Use direct writes only for exceptions documented in the matching reference guide. Missing Cobuild coverage does not authorize a new direct-write path.
8. Use visual recipes by default. A code recipe is appropriate only when the user explicitly requests a code-based transformation.
9. Keep dataset analysis in Dataiku by default.
10. Preserve surrounding flow, storage, and operational context unless the user requests a change.
11. Headless tools and Cobuild capabilities can vary by Dataiku version. If a capability is missing or a tool fails unexpectedly, check the instance's `dataiku_version` against the [Dataiku release notes](https://doc.dataiku.com/dss/latest/release_notes/). Suggest upgrading Dataiku only when the notes confirm that a newer release addresses the issue.
12. If MCP or Cobuild coverage is insufficient, stop and report the gap rather than falling back to raw Python, `dataikuapi`, or ad hoc REST calls.

## Default Workflow — Design Node

Use this workflow on a Design node. For other types, follow the instance-type table.
On Automation, use the relevant inspection/execution guide without creating or editing project definitions.

1. Identify the target project and the user's main object of work.
2. Read the matching reference guide from the routing table below.
3. Follow that guide's inspection flow and read any references it explicitly requires.
4. If the task is read-only, answer from the inspected state.
5. If the task changes in-project assets, switch to `./references/cobuild.md` with grounded names, constraints, and context from the guide.
6. If the task is a documented direct-write exception, follow the matching guide's direct-write path instead of forcing it through Cobuild.
7. Keep the user's main object of work as the primary guide. Read supporting guides only when the primary guide tells you they are relevant.
8. For tasks that span multiple object types, keep one primary guide and read supporting guides for dependent objects or job/run follow-up.
9. Completion status is not enough. Validate by re-reading the changed object and comparing it with what the user asked for. Where the request is specific about names, titles, or values, check them in the saved settings or a data sample, and mention any requirement you could not confirm. Use `./references/jobs.md` when execution may still be in progress.

## Design Guide Routing

| User intent | Guide to read next |
| --- | --- |
| Discover projects, inspect project metadata or variables, orient in a flow, or create a new project | `./references/projects.md` |
| Inspect or update project settings, including Flow display, pipelines, default code envs, project-level container execution defaults, or Cobuild project instructions | `./references/projects/settings.md` |
| Inspect the instance project-folder hierarchy or organize projects into project folders | `./references/project-folders.md` |
| Inspect, create, update, or publish an API Service for deployment | `./references/api-services.md` |
| Inspect, create, or publish a project bundle for deployment | `./references/project-bundles.md` |
| Build, modify, or continue project-level work through Cobuild | `./references/cobuild.md` |
| Inspect datasets, schema, samples, or metrics; export a local CSV; or create an Uploaded Files dataset | `./references/datasets.md` |
| Inspect recipes, choose a recipe family, or ground a flow transformation | `./references/recipes.md` |
| Select which container one existing recipe, ML task, WebApp backend, Knowledge Bank, or agent tool runs in | `./references/container-execution.md` |
| Run an existing dataset or recipe, or track jobs, waits, and logs | `./references/jobs.md` |
| Inspect managed folders, create one on a chosen connection, or upload a user-supplied local file into one | `./references/managed_folders.md` |
| Inspect the project library or write one user-supplied local source file | `./references/project-libraries.md` |
| Inspect connections or choose a valid connection | `./references/connections.md` |
| Create, extend, test, or package a Dataiku plugin from local source | `./references/plugin-development.md` |
| Dataiku administrative tasks: (e.g. users, groups, code environments, general settings, etc.) | `./references/administration.md` |
| Inspect ML analyses, trained models, or saved models | `./references/machine-learning.md` |
| Inspect LLMs, Knowledge Banks, or RAG LLMs | `./references/llms-and-knowledge-banks.md` |
| Inspect agents or agent tools | `./references/agents.md` |
| Inspect Agent Reviews | `./references/agent-reviews.md` |
| Inspect dashboards | `./references/dashboards.md` |
| Inspect insights | `./references/insights.md` |
| Find or run installed macros, inspect parameters, or retrieve macro results | `./references/macros.md` |
| Inspect scenarios and automation history, or run an existing scenario | `./references/scenarios.md` |
| Inspect semantic models | `./references/semantic-models.md` |
| Inspect WebApps and backend state | `./references/webapps.md` |
| Inspect wiki hierarchy or article content | `./references/wikis.md` |
| Inspect Data Quality rules and outcomes | `./references/data-quality.md` |
| Share a dataset from another project into the current project, or inspect cross-project sharing | `./references/cross-project-sharing.md` |
| Discover datasets through Data Collections | `./references/data-collections.md` |
| Port logic from Alteryx, SAS, Excel, or similar tools into Dataiku | `./references/migrations.md` |

## Routing Notes

- `./references/cobuild.md` is the default write path for in-project assets, but it should be grounded by the relevant guide first.
- Direct writes are limited to documented exceptions.
- `./references/jobs.md` is the follow-up guide after builds, runs, training, or other uncertain execution. For Deployer updates, follow `./references/deployer.md` for future polling and deployment history.
