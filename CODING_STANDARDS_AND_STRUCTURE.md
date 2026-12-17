# CODING_STANDARDS_AND_STRUCTURE.md

## Scope
These rules apply when Claude Code (or another coding agent) is **contributing to this repository** — adding or modifying MCP tools, skills, prompts, or supporting infrastructure.

## Local Setup

```bash
# Requires Python 3.10+ and uv (https://docs.astral.sh/uv/)
uv sync  # creates .venv and installs the project with its dependencies
uv run pre-commit install --install-hooks  # enable pre-commit + commit-msg hooks
```

Pre-commit runs file hygiene, `ruff check`, and `uv-lock` before each commit, and
validates the commit message against Conventional Commits. The same hooks run in CI
(`.github/workflows/ci.yml`). Run them manually across the tree with
`uv run pre-commit run --all-files`.

Set environment variables:

```bash
export DKU_DSS_URL="https://your-instance.dataiku.com"
export DKU_INSTANCE_TYPE="design"
export DKU_API_KEY="your-api-key"
```

## Contribution Scope

| What to change | Where |
| --- | --- |
| MCP tool logic | `dataiku_mcp/tools/**/*.py` |
| Shared Dataiku SDK client construction | `dataiku_mcp/utils/dataiku_clients.py` |
| Shared Dataiku permission checks | `dataiku_mcp/utils/permissions.py` |
| Shared validation helpers | `dataiku_mcp/utils/validation.py` |
| Workflow prompts | `dataiku_mcp/prompts/workflows.py` |
| Project/dataset/folder/recipe/ML skills | `skills/**/SKILL.md` |
| Cobuild conversation tools | `dataiku_mcp/tools/cobuild.py` |

## Stdio Credentials

- `StdioDSSInstanceConfig` requires exactly one non-empty `api_key` or
  `api_ticket`, enforced by an after-model validator. The unused credential is
  `None`; both credentials are hidden from representations and preserved when
  converting to a runtime `DSSInstance`.
- Runtime `DSSInstance` credentials both default to `None`; HTTP conversion
  omits them because authentication uses a request-scoped bearer token. Use
  keyword arguments when constructing runtime instances.
- When `DKU_IS_CODE_STUDIO` is non-empty, environment loading uses
  `DKU_API_TICKET` and builds the URL from `DKU_BACKEND_PROTOCOL`,
  `DKU_BACKEND_HOST`, and `DKU_BACKEND_PORT`. Its required `instance_type` comes
  from `DKU_NODE_TYPE`; an explicit target requires `DKU_INSTANCE_TYPE`. Translate
  missing required environment keys into clear `ValueError` messages and let
  Pydantic validate present values. Load the explicit
  `DKU_DSS_URL` / `DKU_API_KEY` instance first and the Code Studio instance second;
  both remain switchable. Reject duplicate environment names. Missing or invalid
  credentials fail validation rather than silently discarding an instance.
- Store raw PEM `DKU_SERVER_CERT` in a private process-owned temporary file and
  carry its path as runtime-only `encrypted_rpc_cert_path`. Keep files alive
  across configuration resets for pinned requests and clients, and clean up at
  process shutdown. Never return certificate paths in tool responses or persist
  them in profiles. Client verification uses the path or the normal trust store;
  only explicit environment instances honor `DKU_NO_CHECK_CERTIFICATE`.
- Client construction maps `api_key` to the SDK's `api_key` parameter and
  `api_ticket` to `internal_ticket`. HTTP requests forward verified provider ID tokens using
  `jwt_bearer_token` authentication and do not use the stdio credential rule.
- The setup UI continues to accept API keys. Profile files use the same stdio
  validation and omit unused credentials when saved.

## Error Handling
- Prefer simple, readable tool handlers: keep top-level control flow short, avoid repeated Dataiku lookups, and use local helpers only when they improve clarity.
- Keep MCP as a thin adapter: validate behavior invariants at the boundary (for example non-empty required lists and allowed mode values), and let Dataiku validate deeper domain-specific constraints.
- For single-operation tools, prefer raising exceptions for invalid preconditions or missing objects instead of returning serialized `{"error": ...}` payloads.
- Reserve serialized per-item error payloads for APIs that intentionally support partial success (for example batch or multi-operation endpoints).
- Do not mix raised exceptions and serialized `{"error": ...}` responses for the same failure class within one tool.

## Tool Input Validation
- Assume FastMCP/Pydantic type validation for tool signatures; avoid duplicating type checks in tool code unless there is a clear compatibility/safety reason.
- Keep validation for structured inputs (JSON payloads/lists), enum-like parameters, and semantic risk parameters (`overwrite`, `drop_data`, replace modes, recursive build modes).
- Put reusable validation logic in `dataiku_mcp/utils/validation.py` and reuse those helpers from tool modules instead of creating ad-hoc local validators.
- When reducing validation, preserve existing destructive-action safeguards and return clear errors from downstream API calls.

## Async And Blocking Style
- Prefer `async def` for MCP tool handlers.
- Keep blocking SDK/API calls fully inside `run_blocking(...)`.
- Prefer minimal blocking call wrappers (`await run_blocking(lambda: blocking_call(...))`) over nested local `_run` helpers when readability is improved.
- Prefer nested local `_run` helpers when the blocking logic is multi-step (branching, loops, error handling, or several intermediate values), even if a long lambda is possible.
- Keep data shaping/transformations outside `run_blocking(...)` unless they are expensive enough to justify offloading.
- Avoid evaluating SDK client construction/calls on the event loop thread before `run_blocking(...)`.

## MCP API Design
- Treat user confirmation as a harness concern (for example user-confirmation mode vs yolo mode in the caller).
- Do not add boolean confirmation flags (`confirm*`) to tool APIs; they are not reliable authorization boundaries for agent callers.
- Represent destructive intent through semantic operation parameters (for example `overwrite=true`, `drop_data=true`, `mode="replace"`, `job_type="RECURSIVE_FORCED_BUILD"`).

## Tool Metadata

- Every registered tool declares `meta.allowed_instance_types` using the shared presets in `dataiku_mcp/instance_policy.py`. Middleware enforces this declaration against the request-pinned instance before credential binding or dispatch; missing or malformed declarations fail closed. Keep the complete catalog visible and extend the exact policy contract in `tests/test_instance_policy.py` when adding or changing a tool.

- Give each tool a short human title and a one-line description of what it is for and when to reach for it.
- State verified minimum Dataiku server versions for capabilities introduced after Dataiku 14.7. Do not add version notices merely because Headless newly exposes functionality already available in Dataiku 14.7. SDK dependency versions and Dataiku server requirements are distinct.
- Put a whole-tool version requirement in its docstring; put a newer optional argument's requirement in its argument description without implying that the existing tool requires the newer server. Repeat compatibility information in skill references only when it changes the recommended workflow.
- Do not infer version incompatibility from a generic API exception; check the instance version and the feature's requirements.
- The tool catalog is re-sent to the model on every turn of every session, used or not. Keep workflow detail and safety rules in the relevant `skills/**/references/` guide, which loads on demand, and describe only parameters whose correct use a name and type cannot convey.
- Set `readOnlyHint`, `destructiveHint`, and `openWorldHint` explicitly, classified from the handler's actual code paths rather than its name. Omit `idempotentHint` where it cannot apply. A tool whose effect depends on a runtime argument is catalogued at its maximum possible effect.
- `destructiveHint` is true when the handler can remove or overwrite state the call does not itself carry: a delete, a file or dataset overwrite, a wholesale list or collection replacement, a null-clears-field patch, or an execution that rewrites its outputs. It is false when the operation only adds state or fails on conflict.
- `openWorldHint` is false throughout: a tool's reach is the one configured Dataiku instance and the local host, which is a closed domain. Reaching a third-party system *through* that instance — an external connection, an LLM provider — does not open it.
- Annotations are catalog-time labels for host UX. They are not authorization and never replace an argument check, a permission, or a confirmation policy.
- Give a fixed-value parameter a `Literal` so its allowed values ride in the schema, and drop the `require_allowed_value` check it replaces. Keep the check and describe the values in prose instead when it normalizes input (for example `.upper()`), since a `Literal` would reject values that work today, or when the value set is large enough that listing it in every catalog send costs more than a description.

## Cobuild Write-Routing Convention
- This server intentionally does not expose direct create/update/delete tools for in-project flow and analytic assets (recipes, ML analyses, dashboards, insights, agents, agent tools, scenarios, webapps, wiki articles, data quality rules, knowledge banks, semantic models, evaluation stores). Project-level building goes through `dataiku_mcp/tools/cobuild.py`'s Cobuild conversation tools instead. `set_container_exec_config` is the narrow, placement-only exception; deployment bundle packaging, API Service authoring and Agent Management monitoring provisioning are the fixed exceptions below. All other changes stay with Cobuild.
- Do not add a new direct write tool for an in-project asset type beyond the fixed exceptions below. If a gap in Cobuild's coverage is found, note it in the relevant SKILL.md rather than adding an MCP write tool around it.
- A new direct write tool is only justified when the operation is cross-project, instance-level, or must happen before a project/Cobuild conversation exists, apart from the fixed exceptions below. The fixed bootstrap exceptions are `create_project`, `create_upload_dataset`, `create_managed_folder`, `upload_file_to_managed_folder`, `write_project_library_file`, and `set_project_variables`; all but `create_project` write into a project, and each creates a container or carries local content rather than building logic. The other fixed exceptions are deterministic execution of existing assets (`build_datasets`, `run_recipe`, `run_scenario`, `run_macro`, `get_macro_result`, `abort_macro_run`, `abort_job`, which stops an existing job, and `get_dataset_metrics`, which recomputes a dataset's existing metric probes so a read does not return stale stored values) and deterministic container execution placement for an existing object (`set_container_exec_config`). The fixed deployment-packaging exception is `create_project_bundle`, `publish_project_bundle`, and `delete_project_bundle` on Design: they may update bundle-content export options, package existing assets, publish through the configured Project Deployer, and delete exported bundles from Design. They do not construct analytic logic or activate bundles on Automation. The fixed API Service exception is `create_api_service`, `update_api_service`, `create_api_service_package`, and `publish_api_service_package` on Design: they may create an empty service, rename it, upsert or explicitly remove endpoint definitions, package it and publish through the configured API Deployer. They preserve service authentication and do not construct underlying Flow/model assets or activate deployments.
- The fixed Agent Management monitoring exception is `agent-management.setup_monitoring`: it may provision SDK-defined monitoring resources for the selected agent in an existing project and enable supported monitoring capabilities. Initial collection and uptime-test participation are opt-in. This does not permit general project construction.

## Fixed Tool Surface

- `runtime/run_mcp.py` is the single launcher. It requires `--transport stdio` for the local plugin or `--transport http` for the authenticated Streamable HTTP deployment. Keep the transports explicitly selected and preserve the same registered tool catalog.
- Register one stable, directly visible MCP tool catalog. Do not change registration when instances switch. The bounded operation-registry pilot exposes fixed search/describe/read/write tools; operation discovery does not dynamically register MCP tools.
- Classify v1 tools with `PROJECT_READ_POLICY`, `PROJECT_EXECUTION_POLICY`, `ADMIN_POLICY` or `PROJECT_EDIT_POLICY`; use `API_OPERATIONS_POLICY` for shared operation tools and `INSTANCE_MANAGEMENT_POLICY` for connection controls. The categories describe purpose: execution includes status/polling, administration includes instance inspection and project folders, and project edits include project Cobuild.
- Only the `INSTANCE_MANAGEMENT_POLICY` group is exempt from requiring a selected profile. All v1 and v2 Dataiku tools, including operation search/describe, require one. Read/write execution handlers validate their selected operation directly.
- Every tool declares allowed_instance_types metadata. Middleware enforces it against the pinned request instance before backend credential binding. Operation handlers additionally enforce the selected operation’s instance policy, read/write effect, arguments and transport before invoking its SDK adapter; missing declarations fail closed.
- `SUPPORTED_DSS_INSTANCE_TYPES` identifies types served by the DSS client independently of project-tool policies; Govern uses its own SDK client.
- Product operations use public Python SDK methods only; do not call private transport helpers or add direct endpoint fallbacks. Govern execution is stdio-only.
- Operation arguments use one Pydantic model for discovery and execution. Never accept caller-supplied HTTP methods or paths. Keep backend requirements and response projections explicit; catalog presence does not verify live server support. Preserve Cobuild routing for in-project asset construction.
- The registered set is the contract; `tests/test_tool_surface.py` pins the exact catalog. Any tool add/remove/rename updates that pinned set in the same change.

## Guardrails
- Do not hardcode instance-specific values (project keys, model IDs, LLM IDs, code env names, connection names) as defaults in tools or skills.
- Use snapshot corpora to learn structure and common key patterns, not tenant-specific values.
- Keep behavior changes minimal and explicit; preserve backward compatibility unless a bug or safety issue requires change.
- Avoid committing sensitive snapshot files if they contain internal identifiers.

## Validation

When upgrading the SDK or extending existing tools, verify that existing calls
remain compatible with older supported Dataiku servers, including calls that omit new
optional arguments and default request fields newly emitted by the SDK. Add
focused SDK/transport tests where relevant. Document validation limits when live
legacy servers are unavailable.

Run a syntax check before committing Python changes:

```bash
PYTHONPYCACHEPREFIX=/tmp/pycache uv run python -m py_compile $(find dataiku_mcp -name '*.py')
```

Run the MCP server locally to verify end-to-end:

```bash
uv run --quiet --locked --script ./runtime/run_mcp.py --transport stdio  # exactly what every manifest runs
```

`uv` 0.12.0 or later is a runtime prerequisite for the plugin. **`runtime/run_mcp.py`** is the server entry point: its [PEP 723](https://peps.python.org/pep-0723/) inline metadata declares pinned dependencies and `requires-python`, so uv creates an isolated cached environment without a project install. `dataiku_mcp` is imported from the working tree, so source edits take effect immediately, while local edits to dependencies do not.

The launcher validates its arguments, loads the repository-root `.env` without
overriding real environment variables, and only then imports `dataiku_mcp`.
Direct package imports do not load `.env`; embedding callers own environment
setup before import.

The inline metadata and its adjacent `runtime/run_mcp.py.lock` resolve independently of the project `uv.lock`. The `==` pins are the direct dependency constraints for plugin launches; the script lock records the complete direct and transitive resolution. Bump direct pins deliberately, then regenerate and commit the script lock with `uv lock --script runtime/run_mcp.py`. Every launcher uses `--locked`, so a stale or absent script lock fails before server startup rather than resolving on a user's machine.

The inline dependency list duplicates `[project].dependencies`; `tests/test_pep723_launcher.py` fails if the two drift apart.

Inspect the registered MCP server surface without starting a transport:

```bash
uv run fastmcp inspect dataiku_mcp/__init__.py:mcp --skip-env
```

## Commit Messages

This repo uses [Commitizen](https://commitizen-tools.github.io/commitizen/) with the Conventional Commits format — `type(scope): subject` (e.g. `feat(recipes): …`, `fix(mcp): …`, `chore: …`). Commitizen is installed via the `dev` dependency group (`uv sync`).

```bash
uv run cz commit                               # guided, interactive commit
uv run cz check --rev-range origin/main..HEAD  # validate your branch's messages
uv run cz bump --dry-run                       # preview the next version (writes nothing)
```

Use Conventional Commit titles when squash-merging feature and fix PRs into
an active `release/X.Y.Z` branch. On the final feature/fix branch, commit the
feature changes and run `uv run python scripts/finalize_release.py release/X.Y.Z`.
Review and commit the generated versions, lockfile and changelog in that same PR.
The command requires a clean worktree and current main/release history; rerun it
on committed updates to refresh an unpublished release's notes. There is no
separate preparation branch, PR, or workflow dispatch.

Only release branches merge into `main`, using a merge commit to preserve the
batch's history. Successful push CI on that exact merge commit automatically
publishes the release. Manual dispatch of `.github/workflows/bump.yml` with the
release-to-main `release_pr` number remains available for recovery. Neither
protected branch receives direct version pushes. Nothing is published to PyPI.
See `RELEASE.md` for release and recovery instructions.

## PR Checklist
- [ ] Changes are limited to intended scope
- [ ] Commit messages follow Conventional Commits (`uv run cz check`)
- [ ] Python syntax check passes (`py_compile` on all modified `.py` files)
- [ ] Relevant `SKILL.md` files updated if tool behavior or payloads changed
- [ ] No instance-specific values (project keys, model IDs, LLM IDs, connection names) introduced
- [ ] No sensitive data committed in skill files and JSON examples taken from real example object payloads
- [ ] `README.md` updated if tool count, setup steps, or usage changed
