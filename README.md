<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/dataiku-lockup-white.svg">
  <img alt="Dataiku" src="docs/assets/dataiku-lockup-black.svg" width="280">
</picture>

<h1><code>$&nbsp;dataiku-headless</code></h1>

<p><strong>Dataiku Headless: Agentic Analytics, Data Science, and AI Development powered by Dataiku Cobuild</strong></p>

<p><code>SUPERVISE&nbsp;·&nbsp;DELEGATE&nbsp;·&nbsp;VERIFY</code></p>

<p>
  <a href="LICENSE"><img alt="License: Apache 2.0" src="https://img.shields.io/badge/License-Apache_2.0-blue.svg"></a>
  <img alt="Python 3.10+" src="https://img.shields.io/badge/python-3.10%2B-blue.svg">
  <a href="https://gofastmcp.com"><img alt="Built with FastMCP" src="https://img.shields.io/badge/MCP-FastMCP-8A2BE2"></a>
</p>

</div>

---

## About Dataiku Headless

Dataiku Headless is an MCP server with tools for working in Dataiku, plus skills that teach AI assistants how to use them. Connect it to a Dataiku instance, and your AI assistant can build data pipelines, models, dashboards, agents, and more.

Install the plugin from the [Claude Code](#claude-code-cli), [Codex](#codex-cli), or [GitHub Copilot](#github-copilot-cli) plugin marketplace, or use the portable Agent Plugins package for Cursor and Kiro. Snowflake CoCo uses its native plugin definition.

## Requirements

Dataiku Headless uses [uv 0.12.0 or later](https://docs.astral.sh/uv/getting-started/installation/) to provide its isolated Python runtime and pinned dependencies. You do not need to install it before installing the plugin: the setup skill checks for uv and, with your approval, can run the official installer for your platform.

## Get started with the Codex app or Claude Desktop app

Install the plugin, then select or ask **Set up Dataiku Headless**. In Claude Code, you can explicitly run `/headless:dataiku-headless-setup`. The setup skill checks the local runtime, helps install uv when needed, and securely saves your Dataiku URL and personal API key on your local machine.

To manage saved instances later, ask **Manage Dataiku instances**. The local browser manager groups instances by type and supports adding, editing, deleting, switching, and choosing a startup default. For Design and Automation, test before saving; other types can be saved without testing. Then select **Done**. Saved credentials stay hidden; environment and Code Studio instances are read-only.

Here's how to do it in the Codex app; Claude has a similar plugin-install flow.

![Installing and setting up the Dataiku Headless plugin with Codex](https://github.com/dataiku/dataiku-headless/releases/download/readme-media-v2/headless_install_setup_codex.gif)

Once connected, you can build in Dataiku.

Here, we use the Claude Code CLI to build a visual pipeline to clean up hospital admissions data, train a model to predict readmission within 30 days, then make predictions for new patients:

![Building a Dataiku project with Dataiku Headless and Claude Code](https://github.com/dataiku/dataiku-headless/releases/download/readme-media-v1/headless_demo_claude_code.gif)

## Install with another agent

`dataiku-headless` also works with GitHub Copilot CLI, Snowflake CoCo (Cortex Code), Cursor, OpenCode, and custom MCP-compatible agents. Supported plugin installations start the same local MCP server; custom MCP clients require their own server configuration.

> **First launch:** If Dataiku Headless tools are unavailable, first check that `uv` is installed and on your `PATH`:
>
> ```bash
> uv --version
> ```
>
> If the command is not found (or reports a version below 0.12.0), install uv using the [official installation guide](https://docs.astral.sh/uv/getting-started/installation/), then fully restart your agent app. If uv is available, the first launch may still take a little longer; wait a minute and restart the app once. An agent with local-command access can perform this check and, with your approval, run the appropriate installer for your platform.

### Codex CLI

```bash
codex plugin marketplace add https://github.com/dataiku/dataiku-headless.git
codex plugin add dataiku-headless@dataiku
```

### Claude Code CLI

```bash
claude plugin marketplace add https://github.com/dataiku/dataiku-headless.git
claude plugin install headless@dataiku
```

### GitHub Copilot CLI

```bash
copilot plugin marketplace add dataiku/dataiku-headless
copilot plugin install dataiku-headless@dataiku
```

### Grok CLI

```bash
grok plugin install dataiku/dataiku-headless --trust
```

### Cursor Agent CLI

```bash
cursor agent plugin marketplace add github.com/dataiku/dataiku-headless
# Tip: use /plugins in interactive mode to install the `dataiku-headless` plugin from this marketplace.
```

### Snowflake CoCo

```bash
cortex plugin install dataiku/dataiku-headless
```

Codex/ChatGPT, GitHub Copilot/VS Code, Cursor, and Kiro use the
[Agent Plugins 1.0.0](https://agent-plugins.org/specification) package at the
repository root. Relative MCP launch paths avoid Cursor's documented lack of
[standard plugin-variable expansion](https://cursor.com/docs/plugins). Claude Code and CoCo retain native manifests;
their [Claude Code](https://code.claude.com/docs/en/plugins/manifest-reference) and
[Cortex Code](https://docs.snowflake.com/en/user-guide/cortex-code/cortex-code-plugins)
documentation does not establish Agent Plugins support. Client-specific
marketplace catalogs remain necessary. Claude Code uses the identifier
`headless`; the portable package and CoCo use `dataiku-headless`.

OpenCode and Grok's current plugin documentation does not establish support for
the standard's root `mcp.json` discovery. Configure their MCP integration separately
when portable loading is unavailable; a skills-only installation does not connect
the server.

Support references (reviewed November 11, 2026):
[Codex/ChatGPT](https://developers.openai.com/plugins/build/plugins),
[Copilot](https://docs.github.com/en/copilot/reference/copilot-cli-reference/cli-plugin-reference),
[VS Code](https://code.visualstudio.com/docs/agents/reference/agent-plugin-reference),
[Kiro](https://kiro.dev/docs/powers/create/),
[OpenCode](https://opencode.ai/docs/build/plugins/), and
[Grok](https://github.com/xai-org/grok-build/blob/main/crates/codegen/xai-grok-pager/docs/user-guide/09-plugins.md).

The portable format has no `env_vars` forwarding mechanism. Use the setup skill
to save local profiles. Environment-based configuration, including Code Studio
variables, is available only when the harness supplies those variables to the
server; ambient environment inheritance is not guaranteed.


### Kiro

In the Kiro IDE, open **Powers** → **Add Custom Power** → **Import power
from GitHub** and enter this repository's URL. Kiro registers the MCP server
from the root `mcp.json` and loads the skills. These instructions cover the IDE.

**Branch imports:** Kiro splits GitHub `/tree/<branch>/<subdirectory>` URLs
at the first slash after `tree`. Branch names containing `/`, such as
`one-off/agent-plugin`, are therefore interpreted incorrectly. Use a branch
without a slash, or clone the desired branch and choose **Import power from a
folder** instead.

**Credentials:** ask **Set up Dataiku Headless** to save a local profile in
`~/.dataiku/stdio-config.json`. See [Where configuration lives](#where-configuration-lives)
for path overrides. Do not rely on shell exports reaching Kiro's MCP subprocess;
ambient environment inheritance is not guaranteed.

**Verify:** check the Dataiku server in Kiro's **MCP Servers** panel, then use
`get_current_instance` and a read-only call such as `list_projects` to confirm
the selected instance and Dataiku access.

### Other AI assistants

#### MCP

Add the following to your `.mcp.json` from a checkout of this repository:

```json
{
  "mcp": {
    "dataiku": {
      "type": "local",
      "command": ["uv", "run", "--quiet", "--locked", "--script", "./runtime/run_mcp.py", "--transport", "stdio"],
      "enabled": true
    }
  }
}
```

#### Skills

The `skills/*/SKILL.md` files follow the universal skill format:

```bash
npx skills add dataiku/dataiku-headless
```

## What it does

Dataiku Headless is an MCP server and agent skill library for operating Dataiku from an AI agent. Connect it to a Dataiku instance to inspect projects, gather context, and use Cobuild—Dataiku's agent for building data pipelines, analytics, machine learning models, multi-agent workflows, applications, and automation pipelines.

Cobuild runs as a retained conversation through MCP tools. This repository intentionally keeps its own tool surface small: inspection tools, three deterministic executions of existing assets (`build_datasets`, `run_recipe`, and `run_scenario`), narrow configuration actions such as selecting which container an existing object runs in, and a few bootstrap actions that Cobuild cannot perform, such as creating a project or uploading a local file.

## Capability reference

For a quick reference to what Headless can inspect, what Cobuild builds, and the
limited direct actions Headless supports, see the
[Headless capability matrix](docs/capabilities.md).

To build or update a Dataiku plugin, follow the
[plugin development guide](skills/dataiku-headless/references/plugin-development.md).

## MCP Server

`dataiku_mcp` is a FastMCP server that exposes Dataiku operations as typed, async MCP tools. Tools are organized by domain: projects, project folders, flow, connections, datasets, data quality, managed folders, recipes, machine learning, insights, dashboards, scenarios, WebApps, wikis, agents, LLMs and knowledge banks, instance plugins, job management, administrative tasks, and Cobuild conversations.

- Async execution for all Dataiku API calls
- Progress notifications for long-running operations
- Server-side authentication for the local stdio plugin (API key, Code Studio API ticket, or `.dataiku/stdio-config.json`)
- Modular architecture by functional domain
- Cobuild conversation tools (`start_cobuild_conversation`, `send_cobuild_message`, `answer_cobuild_confirmation`, `list_cobuild_conversations`) as the default path for project-level asset creation

In local stdio mode, tools do not accept API keys as arguments — authentication is
resolved server-side from environment variables or a config file. Code Studios
provide their hosting instance URL and API ticket automatically.

## Agent Skills

`skills` exposes two prompt-based entrypoints: `dataiku-headless-setup` for first-time installation, runtime recovery, and instance configuration; and `dataiku-headless` for Dataiku work. The main entry skill decides which reference guide to read next, carries the shared operating rules, routes in-project asset changes through Cobuild by default, and documents the narrow direct-write exceptions for bootstrap, cross-project, instance-level, or administrative operations that Cobuild does not handle.

The reference library covers the main Dataiku object areas and workflows, including projects, project folders, datasets, recipes, jobs, connections, code environments, plugins, managed folders, project libraries, data quality, machine learning, agents, agent reviews, scenarios, semantic models, webapps, wikis, dashboards, insights, data collections, cross-project sharing, and migrations.

## Stdio onboarding and authentication

Outside a Code Studio, configure an instance using a personal API key:

1. Ask the agent to **Set up Dataiku Headless** (or run `/headless:dataiku-headless-setup` in Claude Code).
2. Approve the MCP URL prompt.
3. Enter an instance name, choose its type, and supply its Dataiku URL and personal API key.
4. Repeat to add more instances; use `list_instances` and `switch_instance` while working.

Inside a Code Studio, the hosting DSS instance is discovered automatically using
its injected API ticket. No personal API key or setup popup is needed.

API keys and tickets never appear in MCP tool arguments or instance responses.

### HTTPS certificate trust

The server uses the operating system certificate store through `truststore` for
HTTPS connections, including connection tests in the setup page. Corporate CAs
trusted on the machine running Dataiku Headless are trusted automatically; no
CA-bundle environment variable is needed. In a container or remote deployment,
the CA must be trusted inside that environment.

Keep **Skip certificate verification** unchecked. If a saved profile previously
disabled verification, edit it in the instance manager, uncheck that option, and
test and save the connection again.

System trust is activated by `runtime/run_mcp.py` for both stdio and HTTP
transports. Applications that import `dataiku_mcp` directly own their TLS setup.

### Where configuration lives

**Saved profiles.** The setup page stores named instances and a `default_instance`
in a JSON file with user-only (0600) permissions. Credentials are stored in
plaintext. Use `--settings-path PATH` to select the file; otherwise, the server uses:

1. An existing `./.dataiku/stdio-config.json` in the server's working directory.
2. `~/.dataiku/stdio-config.json` otherwise.

Add multiple instances through the setup page or edit the file using
[`.dataiku/stdio-config.json.example`](.dataiku/stdio-config.json.example).
Each profile requires `instance_type`: `design`, `automation`, `deployer`, `govern`, or
`agent-management`. Existing stdio profiles missing this field are automatically
assigned `design` and rewritten on disk before loading. This temporary migration
is scheduled for deprecation by 0.9.0; existing values are preserved and validated.
The configured type determines which tools can run; see the
[instance-type policy](docs/capabilities.md#instance-types). Agent Management, Govern and Deployer
currently support instance controls only. Their status is `unsupported`, without
a DSS connection check. The setup page allows these profiles to be saved without testing.
Design and Automation require a successful connection test.

**Environment override.** To select an explicit target, including inside a Code
Studio, set these three variables in your environment or copy
[`.env.example`](.env.example) to the repository-root `.env`:

```bash
DKU_DSS_URL=https://your-instance.dataiku.com
DKU_INSTANCE_TYPE=design
DKU_API_KEY=your-api-key
```

`DKU_INSTANCE_NAME` optionally names this target (default `dataiku-from-env`).
`DKU_NO_CHECK_CERTIFICATE=true` optionally disables its TLS verification.
The launcher loads `.env` without replacing existing environment values, even
empty ones. Direct package imports do not load `.env`.

**Startup selection.** The active instance is the first available source below:

1. The explicit environment target above.
2. `dataiku-from-code-studio`, discovered when `DKU_IS_CODE_STUDIO` is set, using
   `DKU_BACKEND_PROTOCOL`, `DKU_BACKEND_HOST`, `DKU_BACKEND_PORT`, `DKU_API_TICKET`,
   and the lowercase node type in `DKU_NODE_TYPE`.
3. The saved profiles' `default_instance`.

All sources remain available through `list_instances` and `switch_instance`;
use `get_current_instance` to verify the active instance. Environment instances
take precedence over profiles with the same name. The explicit target must have
a different name from `dataiku-from-code-studio` when both exist. Missing required
credentials or environment types, unsupported types, and duplicate environment names fail startup.

Settings load at startup. Changes through the setup page or instance tools refresh
the saved profiles immediately; manual file edits and environment changes require a restart.

## Run

Every install path above has your harness launch the server itself. Run it standalone only if you're testing it directly — from a clone of this repo:

```bash
uv run --quiet --locked --script ./runtime/run_mcp.py --transport stdio
```

## Customer-managed HTTP deployment

Dataiku Headless supports two connection modes:

| Mode | MCP server | Authentication | Installation |
| --- | --- | --- | --- |
| Local stdio | Runs on the user's workstation | Personal Dataiku API key | Install the local plugin |
| Customer-managed HTTP | Runs as an organization-managed service | Trusted gateway with native PATs, or enterprise OAuth with delegated identity | Use the gateway connection, or install the administrator’s remote OAuth plugin |

Do not enable both Dataiku MCP definitions in the same client. They expose the same tools with different credential ownership and can cause the agent to target the wrong server.

The Dataiku Headless marketplace plugin uses stdio transport. For customer-managed HTTP with native PATs or OAuth, see [Streamable HTTP deployment](docs/http-deployment.md).

## Project Structure

```text
.
├── dataiku_mcp/
│   ├── auth.py                # Dataiku client creation and HTTP token exchange
│   ├── executors.py           # Shared blocking and Cobuild executors
│   ├── tools/
│   │   ├── agents.py          # Agent/agent-version/agent-tool inspection tools
│   │   ├── agent_reviews.py   # Agent review/test/run inspection tools
│   │   ├── cobuild.py         # Cobuild conversation tools (start/send/confirm/list)
│   │   ├── insights.py        # Insight inspection tools, especially chart insights
│   │   ├── connections.py     # Dataiku connection discovery/test tools
│   │   ├── container_exec.py  # Container execution placement write, by object type
│   │   ├── cross_project_sharing.py  # Cross-project sharing inspection tools
│   │   ├── data_collections.py  # Data Collection listing/inspection tools
│   │   ├── data_quality.py    # Dataset Data Quality rule inspection tools
│   │   ├── dashboards.py      # Dashboard inspection tools
│   │   ├── datasets.py        # Dataset inspection tools + local-file upload writes
│   │   ├── evaluation_stores.py  # Evaluation Store inspection tools
│   │   ├── flow.py            # Flow inspection tools
│   │   ├── instances.py       # Multi-instance switching tools
│   │   ├── jobs.py            # Async job status/log/wait/abort tools
│   │   ├── llms_and_knowledge_banks.py  # LLM, Knowledge Bank, and RAG inspection tools
│   │   ├── managed_folders.py # Managed folder inspection tools + local-file upload write
│   │   ├── plugins.py         # Instance plugin lifecycle and managed code environments
│   │   ├── project_folders.py # Project folder hierarchy inspection and organization tools
│   │   ├── projects.py        # Project inspection, creation, variables, and settings
│   │   ├── scenarios.py       # Scenario/run-history/messaging-channel inspection tools
│   │   ├── semantic_models.py # Semantic model inspection tools
│   │   ├── groups.py          # Instance group administration tools
│   │   ├── licensing.py       # Instance licensing status inspection tool
│   │   ├── users.py           # Instance user administration tools
│   │   ├── webapps.py         # WebApp/backend-state inspection tools
│   │   ├── wikis.py           # Wiki article inspection tools
│   │   ├── project_libraries.py  # Project library inspection/search + local-file write
│   │   ├── recipes.py         # Recipe inspection tools
│   │   ├── machine_learning/  # ML analysis/saved-model inspection tools
│   │   └── utils/             # Tool validation and response-shaping utilities
│   ├── config/                # Models, stdio/HTTP configuration, and request routing
│   ├── server.py              # FastMCP construction, middleware, and transport startup
│   ├── setup_server.py        # Temporary loopback page used by URL elicitation
│   └── __init__.py            # Public API and tool-registration composition root
├── skills/
│   └── dataiku-headless/
│       ├── SKILL.md                # Single `dataiku-headless` entry skill: route, inspect, delegate, verify
│       └── references/
│           ├── administration.md   # Route instance-level user, group, and licensing tasks
│           ├── cobuild.md          # Default in-project write path via Cobuild
│           ├── project-folders.md  # Project folder hierarchy inspection and organization
│           ├── projects.md         # Project discovery, metadata, variables, and flow orientation
│           ├── datasets.md         # Dataset inspection/profiling + Uploaded Files direct-write exception
│           ├── recipes.md          # Recipe inspection and recipe-family routing
│           ├── container-execution.md  # Container execution placement for one existing object
│           ├── jobs.md             # Dataiku job tracking, waiting, aborting, and log inspection
│           ├── connections.md      # Connection discovery and capability inspection
│           ├── machine-learning.md # ML analysis, trained-model, and saved-model inspection
│           ├── agents.md           # Agent and agent-tool inspection
│           ├── ...                 # Additional references for dashboards, insights, scenarios, wikis, migrations, and more
│           └── recipes/            # Nested recipe-family and shared recipe references
├── runtime/
│   ├── launcher.sh             # Inactive legacy fallback retained for possible future use
│   ├── run_mcp.py              # Server entry point: PEP 723 script pinning the runtime deps inline
│   └── run_mcp.py.lock         # Committed, full dependency resolution for the entry point
├── .claude-plugin/
│   ├── plugin.json             # Claude Code plugin manifest (skills + stdio MCP)
│   └── marketplace.json        # Marketplace catalog (single-plugin, source: "./")
├── plugin.json                 # Agent Plugins identity and OpenAI metadata
├── mcp.json                    # Portable stdio MCP configuration
├── .cortex-plugin/
│   └── plugin.json             # Cortex Code native manifest
├── .cursor-plugin/
│   └── marketplace.json        # Cursor marketplace catalog
├── .github/plugin/
│   └── marketplace.json        # GitHub Copilot marketplace catalog
├── .agents/plugins/
│   └── marketplace.json        # Codex/ChatGPT marketplace catalog
├── CODING_STANDARDS_AND_STRUCTURE.md  # Contributor guide
└── pyproject.toml
```

## Contributing

Start with [`CONTRIBUTING.md`](CONTRIBUTING.md) to report an issue or open a pull request. `CODING_STANDARDS_AND_STRUCTURE.md` has local setup, coding standards, guardrails, and the PR checklist; [`RELEASE.md`](RELEASE.md) covers collecting changes on `release/X.Y.Z`, finalizing the batch, and publishing its reviewed merge into `main`.

## License

Licensed under the **[Apache License 2.0](LICENSE)**. Copyright 2026 Dataiku.

HTTP gateways can pin each call to a catalog instance with `X-Dataiku-Instance`,
without changing the user’s saved selection. See [HTTP deployment](docs/http-deployment.md#request-scoped-instance-selection-for-gateways).

Trusted HTTP gateways can also use native Dataiku PATs without an identity provider: authenticate the gateway separately and send a request-scoped user API key. See [gateway authentication](docs/http-deployment.md#trusted-gateway-with-forwarded-api-keys).
